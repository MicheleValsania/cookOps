"""Mailbox connector: reads purchase documents attached to e-mails (IMAP over TLS, read only).

Works with any platform or supplier that can send or forward invoices by e-mail (Sage, the accountant,
suppliers), so it is the first connector and the fallback for the others.

The mailbox is never modified: messages are opened with BODY.PEEK (they stay unread) and the position
is kept in CookOps (UID cursor), not as flags on the server.
"""

from __future__ import annotations

import email
import imaplib
import io
import posixpath
import re
import ssl
import zipfile
from datetime import date, timedelta
from email import policy
from email.message import EmailMessage
from email.utils import parseaddr

from apps.integration.connectors.base import (
    MAX_FILE_BYTES_DEFAULT,
    BaseConnector,
    ConnectorError,
    FetchBatch,
    IncomingFile,
)

PDF_TYPES = {"application/pdf", "application/x-pdf"}
XML_TYPES = {"application/xml", "text/xml"}
ZIP_TYPES = {"application/zip", "application/x-zip-compressed"}
ZIP_MAX_MEMBERS = 50
FIRST_RUN_DAYS_DEFAULT = 30
HOST_RE = re.compile(r"^[A-Za-z0-9.-]+$")
IMAP_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def _imap_date(value: date) -> str:
    return f"{value.day:02d}-{IMAP_MONTHS[value.month - 1]}-{value.year}"


def _quote_mailbox(name: str) -> str:
    escaped = name.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _safe_filename(name: str, fallback: str) -> str:
    base = posixpath.basename(str(name or "").replace("\\", "/")).strip()
    base = re.sub(r"[\x00-\x1f]", "", base)
    return base[:200] or fallback


def _kind_of(filename: str, content_type: str) -> str | None:
    lower = filename.lower()
    ctype = (content_type or "").lower()
    if lower.endswith(".pdf") or ctype in PDF_TYPES:
        return "pdf"
    if lower.endswith(".xml") or ctype in XML_TYPES:
        return "xml"
    if lower.endswith(".zip") or ctype in ZIP_TYPES:
        return "zip"
    return None


def _content_type_for(kind: str) -> str:
    return "application/pdf" if kind == "pdf" else "application/xml"


def sender_allowed(sender: str, allowed: list[str]) -> bool:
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


class EmailImapConnector(BaseConnector):
    kind = "email_imap"

    @classmethod
    def clean_config(cls, config: dict) -> dict:
        config = dict(config or {})
        host = str(config.get("host") or "").strip().lower()
        if not host or not HOST_RE.match(host):
            raise ValueError("host: indirizzo del server IMAP non valido (es. imap.gmail.com).")
        try:
            port = int(config.get("port") or 993)
        except (TypeError, ValueError):
            raise ValueError("port: numero non valido.") from None
        if not 1 <= port <= 65535:
            raise ValueError("port: numero non valido.")
        username = str(config.get("username") or "").strip()
        if not username:
            raise ValueError("username: utente della casella mancante.")
        folder = str(config.get("folder") or "INBOX").strip() or "INBOX"
        raw_senders = config.get("allowed_senders") or []
        if isinstance(raw_senders, str):
            raw_senders = re.split(r"[,;\s]+", raw_senders)
        allowed_senders = sorted({str(item).strip().lower() for item in raw_senders if str(item).strip()})
        try:
            max_file_mb = int(config.get("max_file_mb") or 20)
        except (TypeError, ValueError):
            raise ValueError("max_file_mb: numero non valido.") from None
        if not 1 <= max_file_mb <= 50:
            raise ValueError("max_file_mb: tra 1 e 50.")
        start_date = str(config.get("start_date") or "").strip()
        if start_date:
            try:
                date.fromisoformat(start_date)
            except ValueError:
                raise ValueError("start_date: data non valida (AAAA-MM-GG).") from None
        return {
            "host": host,
            "port": port,
            "username": username,
            "folder": folder,
            "allowed_senders": allowed_senders,
            "max_file_mb": max_file_mb,
            "start_date": start_date,
            "ai_for_pdf": bool(config.get("ai_for_pdf", True)),
        }

    # --- reading ---------------------------------------------------------------------------------

    def _connect(self) -> imaplib.IMAP4_SSL:
        try:
            conn = imaplib.IMAP4_SSL(
                self.config["host"],
                self.config["port"],
                ssl_context=ssl.create_default_context(),
                timeout=30,
            )
        except (OSError, imaplib.IMAP4.error) as exc:
            raise ConnectorError(f"Server di posta non raggiungibile ({self.config['host']}): {exc}") from exc
        try:
            conn.login(self.config["username"], self.secret)
        except imaplib.IMAP4.error as exc:
            self._logout(conn)
            raise ConnectorError("Accesso alla casella rifiutato: controlla utente e password per app.") from exc
        return conn

    @staticmethod
    def _logout(conn) -> None:
        try:
            conn.logout()
        except Exception:
            pass

    def _first_run_since(self) -> date:
        if self.config.get("start_date"):
            return date.fromisoformat(self.config["start_date"])
        return date.today() - timedelta(days=FIRST_RUN_DAYS_DEFAULT)

    def fetch(self, cursor: dict, limit: int) -> FetchBatch:
        conn = self._connect()
        try:
            typ, _ = conn.select(_quote_mailbox(self.config["folder"]), readonly=True)
            if typ != "OK":
                raise ConnectorError(f"Cartella non trovata nella casella: {self.config['folder']}")
            uidvalidity = self._uidvalidity(conn)
            same_mailbox = bool(cursor) and str(cursor.get("uidvalidity") or "") == uidvalidity
            last_uid = int(cursor.get("last_uid") or 0) if same_mailbox else 0

            if last_uid:
                typ, data = conn.uid("search", None, f"UID {last_uid + 1}:*")
            else:
                # First run (or the server renumbered the mailbox): only recent messages, not the whole history.
                typ, data = conn.uid("search", None, "SINCE", _imap_date(self._first_run_since()))
            if typ != "OK":
                raise ConnectorError("Ricerca dei messaggi non riuscita.")
            uids = sorted(int(item) for item in (data[0] or b"").split() if int(item) > last_uid)
            selected = uids[: max(1, limit)]

            files: list[IncomingFile] = []
            skipped: list[dict] = []
            for uid in selected:
                message = self._fetch_message(conn, uid)
                message_files, reason = self._files_from_message(message, uid=uid, uidvalidity=uidvalidity)
                if reason:
                    skipped.append(
                        {
                            "uid": uid,
                            "from": parseaddr(str(message.get("From") or ""))[1],
                            "subject": str(message.get("Subject") or "")[:200],
                            "reason": reason,
                        }
                    )
                files.extend(message_files)
                last_uid = uid

            return FetchBatch(
                files=files,
                cursor={"uidvalidity": uidvalidity, "last_uid": last_uid},
                skipped=skipped,
                has_more=len(uids) > len(selected),
            )
        finally:
            self._logout(conn)

    @staticmethod
    def _uidvalidity(conn) -> str:
        _typ, values = conn.response("UIDVALIDITY")
        for value in values or []:
            if value:
                return value.decode() if isinstance(value, bytes) else str(value)
        return ""

    @staticmethod
    def _fetch_message(conn, uid: int) -> EmailMessage:
        typ, data = conn.uid("fetch", str(uid), "(BODY.PEEK[])")
        if typ != "OK":
            raise ConnectorError(f"Lettura del messaggio {uid} non riuscita.")
        for item in data or []:
            if isinstance(item, tuple) and len(item) >= 2:
                return email.message_from_bytes(item[1], policy=policy.default)
        raise ConnectorError(f"Messaggio {uid} vuoto.")

    def _files_from_message(self, message: EmailMessage, *, uid: int, uidvalidity: str) -> tuple[list[IncomingFile], str]:
        sender = parseaddr(str(message.get("From") or ""))[1].lower()
        if not sender_allowed(sender, self.config.get("allowed_senders") or []):
            return [], "sender_not_allowed"

        base_metadata = {
            "source_app": "email",
            "email_from": sender,
            "email_subject": str(message.get("Subject") or "")[:300],
            "email_date": str(message.get("Date") or ""),
            "email_message_id": str(message.get("Message-ID") or "")[:300],
        }
        max_bytes = int(self.config.get("max_file_mb") or 20) * 1024 * 1024 or MAX_FILE_BYTES_DEFAULT
        files: list[IncomingFile] = []
        too_large = False
        index = 0
        for part in message.walk():
            if part.is_multipart():
                continue
            filename = part.get_filename() or ""
            content_type = part.get_content_type()
            kind = _kind_of(filename, content_type)
            if kind is None or (not filename and part.get_content_disposition() != "attachment"):
                continue
            payload = part.get_payload(decode=True) or b""
            if not payload:
                continue
            if len(payload) > max_bytes:
                too_large = True
                continue
            index += 1
            name = _safe_filename(filename, f"email-{uid}-{index}.{kind}")
            if kind == "zip":
                members, member_too_large = self._zip_members(payload, max_bytes)
                too_large = too_large or member_too_large
                for member_name, member_kind, member_data in members:
                    files.append(
                        IncomingFile(
                            filename=_safe_filename(member_name, f"email-{uid}-{index}.{member_kind}"),
                            content_type=_content_type_for(member_kind),
                            data=member_data,
                            external_ref=f"imap:{uidvalidity}:{uid}:{index}:{member_name}"[:255],
                            metadata={**base_metadata, "attachment_name": name, "zip_member": member_name},
                        )
                    )
                continue
            files.append(
                IncomingFile(
                    filename=name,
                    content_type=_content_type_for(kind),
                    data=payload,
                    external_ref=f"imap:{uidvalidity}:{uid}:{index}",
                    metadata={**base_metadata, "attachment_name": name},
                )
            )
        if files:
            return files, ""
        return [], "attachment_too_large" if too_large else "no_pdf_or_xml_attachment"

    @staticmethod
    def _zip_members(payload: bytes, max_bytes: int) -> tuple[list[tuple[str, str, bytes]], bool]:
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
                kind = _kind_of(name, "")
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
