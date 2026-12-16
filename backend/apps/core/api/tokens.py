import hashlib
import hmac

from django.conf import settings
from django.core import signing


TOKEN_SALT = "cookops.access.v1"


def legacy_login_passwords() -> list[str]:
    """Passwords accepted by the shared "historic access" login.

    Dedicated COOKOPS_LEGACY_PASSWORDS when configured; otherwise, for backward compatibility,
    the technical COOKOPS_API_KEYS (to be phased out).
    """
    return settings.COOKOPS_LEGACY_PASSWORDS or settings.COOKOPS_API_KEYS


def credential_fingerprint(secret: str) -> str:
    """Short keyed fingerprint of a credential, stored in remembered tokens to revoke them on change."""
    digest = hmac.new(settings.SECRET_KEY.encode("utf-8"), f"cookops-cred:{secret}".encode("utf-8"), hashlib.sha256)
    return digest.hexdigest()[:24]


def issue_access_token(
    *,
    organization_id,
    user_id=None,
    role: str = "owner",
    kind: str = "legacy",
    remember: bool = False,
    credential: str | None = None,
    extra: dict | None = None,
) -> str:
    payload = {
        "organization_id": str(organization_id),
        "role": role,
        "kind": kind,
    }
    if user_id:
        payload["user_id"] = str(user_id)
    if extra:
        payload.update(extra)
    if remember:
        # Long-lived device session: valid until COOKOPS_REMEMBER_TTL_SECONDS, and only while the
        # credential used at login is unchanged.
        payload["remember"] = True
        payload["cred"] = credential_fingerprint(credential or "")
    return signing.dumps(
        payload,
        key=settings.SECRET_KEY,
        salt=TOKEN_SALT,
        compress=True,
    )


def access_token_ttl(remember: bool) -> int:
    return settings.COOKOPS_REMEMBER_TTL_SECONDS if remember else settings.COOKOPS_SESSION_TTL_SECONDS


def read_access_token(token: str) -> dict | None:
    try:
        payload = signing.loads(
            token,
            key=settings.SECRET_KEY,
            salt=TOKEN_SALT,
            max_age=settings.COOKOPS_SESSION_TTL_SECONDS,
        )
    except signing.SignatureExpired:
        # Past the normal session length: only remembered device sessions stay valid.
        try:
            payload = signing.loads(
                token,
                key=settings.SECRET_KEY,
                salt=TOKEN_SALT,
                max_age=settings.COOKOPS_REMEMBER_TTL_SECONDS,
            )
        except (signing.BadSignature, signing.SignatureExpired):
            return None
        if not (isinstance(payload, dict) and payload.get("remember")):
            return None
    except signing.BadSignature:
        return None
    return payload if isinstance(payload, dict) else None


def remembered_credential_is_current(payload: dict, *, user=None) -> bool:
    """A remembered token stops working as soon as the password used to obtain it changes."""
    if not payload.get("remember"):
        return True
    fingerprint = str(payload.get("cred") or "")
    if not fingerprint:
        return False
    if user is not None:
        return hmac.compare_digest(fingerprint, credential_fingerprint(user.password))
    return any(
        hmac.compare_digest(fingerprint, credential_fingerprint(secret)) for secret in legacy_login_passwords()
    )
