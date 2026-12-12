"""Purchase documents attached to an e-mail message, whatever the way the message reached CookOps
(read from a mailbox over IMAP, or forwarded to a dedicated address)."""

from __future__ import annotations

import io
import posixpath
import re
import zipfile
from email.message import EmailMessage
from email.utils import parseaddr

from apps.integration.connectors.base import IncomingFile

PDF_TYPES = {"application/pdf", "application/x-pdf"}
XML_TYPES = {"application/xml", "text/xml"}
ZIP_TYPES = {"application/zip", "application/x-zip-compressed"}
ZIP_MAX_MEMBERS = 50

REASON_SENDER_NOT_ALLOWED = "sender_not_allowed"
REASON_NO_ATTACHMENT = "no_pdf_or_xml_attachment"
REASON_TOO_LARGE = "attachment_too_large"


def safe_filename(name: str, fallback: str) -> str:
    base = posixpath.basename(str(name or "").replace("\\", "/")).strip()
    base = re.sub(r"[\x00-\x1f]", "", base)
    return base[:200] or fallback


def kind_of(filename: str, content_type: str) -> str | None:
    lower = filename.lower()
    ctype = (content_type or "").lower()
    if lower.endswith(".pdf") or ctype in PDF_TYPES:
        return "pdf"
    if lower.endswith(".xml") or ctype in XML_TYPES:
        return "xml"
    if lower.endswith(".zip") or ctype in ZIP_TYPES:
        return "zip"
    return None


def content_type_for(kind: str) -> str:
    return "application/pdf" if kind == "pdf" else "application/xml"


def clean_sender_rules(raw) -> list[str]:
    if isinstance(raw, str):
        raw = re.split(r"[,;\s]+", raw)
    return sorted({str(item).strip().lower() for item in (raw or []) if str(item).strip()})


def sender_allowed(sender: str, allowed: list[str]) -> bool:
    """Empty list = everyone. `metro.fr` or `@metro.fr` = the domain; `x@y.fr` = that address."""
    if not allowed:
        return True
    sender = sender.strip().lower()
    for rule in allowed:
        rule = rule.strip().lower()
        if not rule:
            continue
        if "@" in rule and not rule.startswith("@"):
            if sender == rule:
                return True
        else:
            domain = rule.lstrip("@")
            if sender.endswith("@" + domain):
                return True
    return False


def message_sender(message: EmailMessage) -> str:
    return parseaddr(str(message.get("From") or ""))[1].lower()


def zip_members(payload: bytes, max_bytes: int) -> tuple[list[tuple[str, str, bytes]], bool]:
    """PDF and XML files of a ZIP (e.g. a Sage export), with limits against oversized archives."""
    out: list[tuple[str, str, bytes]] = []
    too_large = False
    try:
        archive = zipfile.ZipFile(io.BytesIO(payload))
    except zipfile.BadZipFile:
        return [], False
    total = 0
    with archive:
        for info in archive.infolist()[:ZIP_MAX_MEMBERS]:
            name = info.filename
            if info.is_dir() or name.startswith("__MACOSX/") or posixpath.basename(name).startswith("."):
                continue
            kind = kind_of(name, "")
            if kind not in {"pdf", "xml"}:
                continue
            if info.file_size > max_bytes or total + info.file_size > max_bytes * 5:
                too_large = True
                continue
            with archive.open(info) as handle:
                data = handle.read(max_bytes + 1)
            if len(data) > max_bytes:
                too_large = True
                continue
            total += len(data)
            out.append((name, kind, data))
    return out, too_large


def files_from_message(
    message: EmailMessage,
    *,
    ref_prefix: str,
    allowed_senders: list[str],
    max_bytes: int,
    extra_metadata: dict | None = None,
) -> tuple[list[IncomingFile], str]:
    """Files to bring in, or an empty list and the reason the message was skipped."""
    sender = message_sender(message)
    if not sender_allowed(sender, allowed_senders):
        return [], REASON_SENDER_NOT_ALLOWED

    base_metadata = {
        **(extra_metadata or {}),
        "email_from": sender,
        "email_subject": str(message.get("Subject") or "")[:300],
        "email_date": str(message.get("Date") or ""),
        "email_message_id": str(message.get("Message-ID") or "")[:300],
    }
    fallback = re.sub(r"[^A-Za-z0-9-]+", "-", ref_prefix)[-40:] or "email"
    files: list[IncomingFile] = []
    too_large = False
    index = 0
    for part in message.walk():
        if part.is_multipart():
            continue
        filename = part.get_filename() or ""
        kind = kind_of(filename, part.get_content_type())
        if kind is None or (not filename and part.get_content_disposition() != "attachment"):
            continue
        payload = part.get_payload(decode=True) or b""
        if not payload:
            continue
        if len(payload) > max_bytes:
            too_large = True
            continue
        index += 1
        name = safe_filename(filename, f"{fallback}-{index}.{kind}")
        if kind == "zip":
            members, member_too_large = zip_members(payload, max_bytes)
            too_large = too_large or member_too_large
            for member_name, member_kind, member_data in members:
                files.append(
                    IncomingFile(
                        filename=safe_filename(member_name, f"{fallback}-{index}.{member_kind}"),
                        content_type=content_type_for(member_kind),
                        data=member_data,
                        external_ref=f"{ref_prefix}:{index}:{member_name}"[:255],
                        metadata={**base_metadata, "attachment_name": name, "zip_member": member_name},
                    )
                )
            continue
        files.append(
            IncomingFile(
                filename=name,
                content_type=content_type_for(kind),
                data=payload,
                external_ref=f"{ref_prefix}:{index}"[:255],
                metadata={**base_metadata, "attachment_name": name},
            )
        )
    if files:
        return files, ""
    return [], REASON_TOO_LARGE if too_large else REASON_NO_ATTACHMENT
