import os
import uuid
from pathlib import Path
from urllib.parse import urlparse, unquote

from django.core.exceptions import ImproperlyConfigured


BASE_DIR = Path(__file__).resolve().parent.parent


def load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip("\"").strip("'")
        os.environ.setdefault(key, value)


load_dotenv(BASE_DIR / ".env")

DEBUG = os.getenv("DJANGO_DEBUG", "false").lower() == "true"
SECRET_KEY = os.getenv("DJANGO_SECRET_KEY", "dev-only-change-me")
if not DEBUG and SECRET_KEY == "dev-only-change-me":
    raise ImproperlyConfigured("DJANGO_SECRET_KEY must be configured when DJANGO_DEBUG is false.")
USE_X_FORWARDED_HOST = os.getenv("DJANGO_USE_X_FORWARDED_HOST", "true").lower() == "true"
if os.getenv("DJANGO_TRUST_X_FORWARDED_PROTO", "true").lower() == "true":
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
# Comma separated; spaces around the names are ignored. On Railway include healthcheck.railway.app, the host
# name of Railway's deployment health check (a refused health check marks the deploy as failed).
ALLOWED_HOSTS = [host.strip() for host in os.getenv("DJANGO_ALLOWED_HOSTS", "*").split(",") if host.strip()] or ["*"]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "apps.core.apps.CoreConfig",
    "apps.catalog.apps.CatalogConfig",
    "apps.purchasing.apps.PurchasingConfig",
    "apps.inventory.apps.InventoryConfig",
    "apps.pos.apps.PosConfig",
    "apps.integration.apps.IntegrationConfig",
    "apps.traccia.apps.TracciaConfig",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "apps.core.api.cors.SimpleCORSMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

def parse_database_url(raw_url: str) -> dict:
    parsed = urlparse(raw_url)
    if not parsed.scheme:
        return {}
    if parsed.scheme not in ("postgres", "postgresql"):
        return {}
    return {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": unquote(parsed.path.lstrip("/")),
        "USER": unquote(parsed.username or ""),
        "PASSWORD": unquote(parsed.password or ""),
        "HOST": parsed.hostname or "",
        "PORT": str(parsed.port or ""),
    }


database_url = os.getenv("DATABASE_URL", "").strip()
database_from_url = parse_database_url(database_url) if database_url else {}

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.getenv("POSTGRES_DB", "cookops"),
        "USER": os.getenv("POSTGRES_USER", "cookops"),
        "PASSWORD": os.getenv("POSTGRES_PASSWORD", "cookops"),
        "HOST": os.getenv("POSTGRES_HOST", "localhost"),
        "PORT": os.getenv("POSTGRES_PORT", "5432"),
    }
}

if database_from_url:
    DATABASES["default"].update({k: v for k, v in database_from_url.items() if v})

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

COOKOPS_API_KEYS = [
    item.strip()
    for item in os.getenv("COOKOPS_API_KEYS", "dev-api-key" if DEBUG else "").split(",")
    if item.strip()
]
if not DEBUG and not COOKOPS_API_KEYS:
    raise ImproperlyConfigured("COOKOPS_API_KEYS must be configured when DJANGO_DEBUG is false.")
COOKOPS_SESSION_TTL_SECONDS = int(os.getenv("COOKOPS_SESSION_TTL_SECONDS", "28800"))
# "Stay signed in on this device" sessions (e.g. kitchen tablets running Traccia). Default 30 days.
COOKOPS_REMEMBER_TTL_SECONDS = max(
    COOKOPS_SESSION_TTL_SECONDS, int(os.getenv("COOKOPS_REMEMBER_TTL_SECONDS", str(30 * 24 * 3600)))
)
COOKOPS_LEGACY_LOGIN_ENABLED = os.getenv("COOKOPS_LEGACY_LOGIN_ENABLED", "true").lower() == "true"
# Shared "historic access" passwords for people (web and Traccia mobile), separate from the technical
# COOKOPS_API_KEYS. While empty, the API keys are still accepted as passwords for backward compatibility.
COOKOPS_LEGACY_PASSWORDS = [
    item.strip() for item in os.getenv("COOKOPS_LEGACY_PASSWORDS", "").split(",") if item.strip()
]
if set(COOKOPS_LEGACY_PASSWORDS) & set(COOKOPS_API_KEYS):
    raise ImproperlyConfigured("COOKOPS_LEGACY_PASSWORDS must not reuse a value of COOKOPS_API_KEYS.")
COOKOPS_REGISTRATION_INVITE_CODE = os.getenv("COOKOPS_REGISTRATION_INVITE_CODE", "").strip()
COOKOPS_REGISTRATION_ENABLED = (
    os.getenv("COOKOPS_REGISTRATION_ENABLED", "false").lower() == "true"
    and bool(COOKOPS_REGISTRATION_INVITE_CODE)
)

# Request header (Django META key) holding the client address set by the hosting proxy. Railway's edge
# overwrites X-Real-IP on every request. Empty value: use the socket address (REMOTE_ADDR).
COOKOPS_CLIENT_IP_META_KEY = os.getenv("COOKOPS_CLIENT_IP_META_KEY", "HTTP_X_REAL_IP").strip()

# Dedicated invoice addresses (<random>@COOKOPS_INBOUND_EMAIL_DOMAIN). Empty domain = feature off.
# Two ways to receive them (one is enough):
# - Resend inbound on a subdomain (e.g. facture.chefside.fr: its own MX, Google Workspace on chefside.fr
#   untouched): COOKOPS_RESEND_WEBHOOK_SECRETS (whsec_…, comma separated during a rotation) and
#   COOKOPS_RESEND_API_KEY (Resend "Full access" key: no read-only permission exists); webhook URL /api/v1/integration/inbound-email/resend/.
# - Cloudflare Email Worker (infra/cloudflare-email-worker) on a domain with a catch-all rule (catch-all is
#   apex-only on Cloudflare): COOKOPS_INBOUND_EMAIL_SECRETS, at least 32 characters each.
COOKOPS_INBOUND_EMAIL_DOMAIN = os.getenv("COOKOPS_INBOUND_EMAIL_DOMAIN", "").strip().lower()
COOKOPS_INBOUND_EMAIL_SECRETS = os.getenv("COOKOPS_INBOUND_EMAIL_SECRETS", "")
COOKOPS_RESEND_WEBHOOK_SECRETS = os.getenv("COOKOPS_RESEND_WEBHOOK_SECRETS", "")
COOKOPS_RESEND_API_KEY = os.getenv("COOKOPS_RESEND_API_KEY", "")

# Team: invitations and password reset links point to the web app. E-mails go out through Resend (same
# COOKOPS_RESEND_API_KEY) from COOKOPS_EMAIL_FROM, an address on a domain verified for sending in Resend,
# e.g. "CookOps <no-reply@facture.chefside.fr>". Empty: nothing is e-mailed and the person who invites
# copies the link and passes it on.
COOKOPS_APP_URL = os.getenv("COOKOPS_APP_URL", "https://app.chefside.fr").strip().rstrip("/")
COOKOPS_EMAIL_FROM = os.getenv("COOKOPS_EMAIL_FROM", "").strip()
COOKOPS_INVITATION_TTL_SECONDS = int(os.getenv("COOKOPS_INVITATION_TTL_SECONDS", str(7 * 24 * 3600)))
# Password reset links (Django token: single use, void as soon as the password changes).
PASSWORD_RESET_TIMEOUT = int(os.getenv("COOKOPS_PASSWORD_RESET_TTL_SECONDS", str(24 * 3600)))

# Shared cache in the database: the login attempt counter must be the same for every gunicorn worker
# and survive restarts. The table is created by `manage.py createcachetable` (railway/run-web.sh).
# In development (DEBUG) the in-memory cache is enough and needs no table.
CACHES = {
    "default": (
        {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}
        if DEBUG
        else {"BACKEND": "django.core.cache.backends.db.DatabaseCache", "LOCATION": "cookops_cache"}
    )
}

DEFAULT_ORGANIZATION_ID = uuid.UUID(
    os.getenv("DEFAULT_ORGANIZATION_ID", "00000000-0000-4000-8000-000000000001")
)
DEFAULT_ORGANIZATION_SLUG = os.getenv("DEFAULT_ORGANIZATION_SLUG", "chefside-france").strip()
DEFAULT_ORGANIZATION_NAME = os.getenv("DEFAULT_ORGANIZATION_NAME", "ChefSide France").strip()

CORS_ALLOWED_ORIGINS = [
    item.strip()
    for item in os.getenv("CORS_ALLOWED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",")
    if item.strip()
]

# Fiches is reached only through its API (service token); CookOps never reads the Fiches database.
FICHES_API_BASE_URL = os.getenv("FICHES_API_BASE_URL", "").strip().rstrip("/")
FICHES_API_SERVICE_TOKEN = os.getenv("FICHES_API_SERVICE_TOKEN", "").strip()

REST_FRAMEWORK = {
    "DEFAULT_VERSIONING_CLASS": "rest_framework.versioning.URLPathVersioning",
    "DEFAULT_VERSION": "v1",
    "ALLOWED_VERSIONS": ("v1",),
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "apps.core.api.authentication.ApiKeyAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": (
        "apps.core.api.permissions.HasValidApiKey",
    ),
    "EXCEPTION_HANDLER": "apps.core.api.exceptions.cookops_exception_handler",
}

TRACCIA_API_BASE_URL = os.getenv("TRACCIA_API_BASE_URL", "").strip().rstrip("/")
# Kitchen app merged into CookOps (apps.traccia): the HACCP screens call it inside this process instead of
# the separate Traccia service. Off until the switch (see docs/railway_deploy.md).
TRACCIA_IN_PROCESS = os.getenv("TRACCIA_IN_PROCESS", "false").strip().lower() in {"1", "true", "yes"}
TRACCIA_API_KEY = os.getenv("TRACCIA_API_KEY", "").strip()
TRACCIA_TIMEOUT_SECONDS = float(os.getenv("TRACCIA_TIMEOUT_SECONDS", "12"))

GOOGLE_DRIVE_FOLDER_ID = os.getenv("GOOGLE_DRIVE_FOLDER_ID", "").strip()
GOOGLE_DRIVE_LABELS_FOLDER_ID = os.getenv("GOOGLE_DRIVE_LABELS_FOLDER_ID", "").strip() or GOOGLE_DRIVE_FOLDER_ID
GOOGLE_DRIVE_INVOICES_FOLDER_ID = os.getenv("GOOGLE_DRIVE_INVOICES_FOLDER_ID", "").strip()
GOOGLE_DRIVE_GOODS_RECEIPTS_FOLDER_ID = os.getenv("GOOGLE_DRIVE_GOODS_RECEIPTS_FOLDER_ID", "").strip()
GOOGLE_DRIVE_UPLOAD_FOLDER_ID = os.getenv("GOOGLE_DRIVE_UPLOAD_FOLDER_ID", "").strip() or GOOGLE_DRIVE_FOLDER_ID
# Daily database backups (manage.py backup_database): a private folder of its own.
GOOGLE_DRIVE_BACKUP_FOLDER_ID = os.getenv("GOOGLE_DRIVE_BACKUP_FOLDER_ID", "").strip()
GOOGLE_DRIVE_OAUTH_CLIENT_ID = os.getenv("GOOGLE_DRIVE_OAUTH_CLIENT_ID", "").strip()
GOOGLE_DRIVE_OAUTH_CLIENT_SECRET = os.getenv("GOOGLE_DRIVE_OAUTH_CLIENT_SECRET", "").strip()
GOOGLE_DRIVE_OAUTH_REFRESH_TOKEN = os.getenv("GOOGLE_DRIVE_OAUTH_REFRESH_TOKEN", "").strip()
GOOGLE_DRIVE_OAUTH_TOKEN_URI = os.getenv("GOOGLE_DRIVE_OAUTH_TOKEN_URI", "https://oauth2.googleapis.com/token").strip()
GOOGLE_DRIVE_TIMEOUT_SECONDS = float(os.getenv("GOOGLE_DRIVE_TIMEOUT_SECONDS", "20"))
DRIVE_IMPORT_WORKER_ENABLED = os.getenv("DRIVE_IMPORT_WORKER_ENABLED", "false").lower() == "true"
DRIVE_IMPORT_WORKER_INTERVAL_SECONDS = int(os.getenv("DRIVE_IMPORT_WORKER_INTERVAL_SECONDS", "300"))
DRIVE_IMPORT_WORKER_SITE_IDS = [
    item.strip()
    for item in os.getenv("DRIVE_IMPORT_WORKER_SITE_IDS", "").split(",")
    if item.strip()
]
DRIVE_IMPORT_WORKER_DOCUMENT_TYPE = os.getenv("DRIVE_IMPORT_WORKER_DOCUMENT_TYPE", "label_capture").strip() or "label_capture"
DRIVE_IMPORT_WORKER_DOCUMENT_TYPES = [
    item.strip()
    for item in os.getenv("DRIVE_IMPORT_WORKER_DOCUMENT_TYPES", "").split(",")
    if item.strip()
]
if not DRIVE_IMPORT_WORKER_DOCUMENT_TYPES:
    DRIVE_IMPORT_WORKER_DOCUMENT_TYPES = [DRIVE_IMPORT_WORKER_DOCUMENT_TYPE]
DRIVE_IMPORT_WORKER_LIMIT = int(os.getenv("DRIVE_IMPORT_WORKER_LIMIT", "80"))
DRIVE_IMPORT_SCAN_LIMIT = int(os.getenv("DRIVE_IMPORT_SCAN_LIMIT", "2000"))
DRIVE_IMPORT_WORKER_AUTO_EXTRACT = os.getenv("DRIVE_IMPORT_WORKER_AUTO_EXTRACT", "true").lower() == "true"
