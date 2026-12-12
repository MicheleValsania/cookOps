"""Invoice connectors: bring files from a source, then the common intake (duplicates, storage, reading).

Two ways in:
- pushed: a message arrives at the dedicated address (receive_inbound_message, called by the webhook);
- pulled: CookOps reads a mailbox (run_connector, from the button or the cron).
Both end in register_files. Nothing is recorded as an invoice here: documents wait for review in Acquisti.
"""

from __future__ import annotations

import email
from datetime import timedelta
from email import policy

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from apps.integration.connectors.base import BaseConnector, ConnectorError, IncomingFile, secret_from_env
from apps.integration.connectors.email_imap import EmailImapConnector
from apps.integration.connectors.inbound_email import InboundEmailConnector, inbound_domain, new_local_part
from apps.integration.connectors.mime import files_from_message
from apps.integration.models import (
    ConnectorKind,
    ConnectorRunStatus,
    DocumentSource,
    DocumentStatus,
    IntegrationDocument,
    InvoiceConnector,
)
from apps.integration.services.document_intake import (
    carries_structured_invoice,
    create_document_from_bytes,
    extract_and_store,
    find_document_by_content,
    sha256_of,
)

CONNECTOR_CLASSES: dict[str, type[BaseConnector]] = {
    ConnectorKind.INBOUND_EMAIL: InboundEmailConnector,
    ConnectorKind.EMAIL_IMAP: EmailImapConnector,
}
DOCUMENT_SOURCE_FOR_KIND = {
    ConnectorKind.INBOUND_EMAIL: DocumentSource.EMAIL,
    ConnectorKind.EMAIL_IMAP: DocumentSource.EMAIL,
}
# A run that crashed without finishing does not block the connector for ever.
STALE_RUN_AFTER = timedelta(minutes=30)
MAX_ERRORS_KEPT = 20
PENDING_READ_LIMIT = 20


class ConnectorBusy(Exception):
    pass


def connector_class(kind: str) -> type[BaseConnector]:
    try:
        return CONNECTOR_CLASSES[kind]
    except KeyError:
        raise ValueError(f"Tipo di connettore sconosciuto: {kind}") from None


def inbound_address(connector: InvoiceConnector) -> str:
    domain = inbound_domain()
    if connector.kind != ConnectorKind.INBOUND_EMAIL or not connector.inbound_local_part or not domain:
        return ""
    return f"{connector.inbound_local_part}@{domain}"


def assign_new_inbound_address(connector: InvoiceConnector) -> str:
    """Give the connector a new random address; the previous one stops working at once."""
    prefix = connector.site.code or connector.site.name
    for _ in range(5):
        candidate = new_local_part(prefix)
        try:
            with transaction.atomic():
                InvoiceConnector.objects.filter(pk=connector.pk).update(
                    inbound_local_part=candidate, updated_at=timezone.now()
                )
        except IntegrityError:
            continue
        connector.inbound_local_part = candidate
        return candidate
    raise RuntimeError("Could not generate a unique address.")


def _empty_result() -> dict:
    return {
        "created": 0,
        "duplicates": 0,
        "read_structured": 0,
        "read_ai": 0,
        "read_failed": 0,
        "not_read": 0,
        "skipped_messages": [],
        "documents": [],
        "errors": [],
        "has_more": False,
    }


def _claim(connector: InvoiceConnector) -> bool:
    now = timezone.now()
    updated = (
        InvoiceConnector.objects.filter(pk=connector.pk)
        .filter(~Q(last_status=ConnectorRunStatus.RUNNING) | Q(last_run_at__lt=now - STALE_RUN_AFTER) | Q(last_run_at__isnull=True))
        .update(last_status=ConnectorRunStatus.RUNNING, last_run_at=now)
    )
    return updated == 1


def _finish(connector: InvoiceConnector, *, status: str, result: dict, error: str = "", cursor: dict | None = None) -> None:
    fields = {
        "last_status": status,
        "last_result": result,
        "last_error": error[:2000],
        "last_run_at": timezone.now(),
        "updated_at": timezone.now(),
    }
    if cursor is not None:
        fields["cursor"] = cursor
    InvoiceConnector.objects.filter(pk=connector.pk).update(**fields)
    connector.refresh_from_db()


def _read(document: IntegrationDocument, *, structured: bool, result: dict, row: dict) -> None:
    try:
        extraction = extract_and_store(document)
    except Exception as exc:  # The document is kept; it can be read again from Acquisti.
        extraction = None
        row["read_error"] = str(exc)[:300]
    if extraction is not None and extraction.status == "succeeded":
        result["read_structured" if structured else "read_ai"] += 1
        row["read"] = "structured" if structured else "ai"
    else:
        result["read_failed"] += 1
        row["read"] = "failed"
        if extraction is not None and extraction.error_message:
            row["read_error"] = extraction.error_message[:300]


def register_files(connector: InvoiceConnector, files: list[IncomingFile], *, use_ai: bool, result: dict) -> bool:
    """Store new files and read them. Returns False when at least one file could not be stored."""
    organization_id = connector.site.organization_id
    all_stored = True
    for incoming in files:
        try:
            if find_document_by_content(organization_id, sha256_of(incoming.data)):
                result["duplicates"] += 1
                continue
            document = create_document_from_bytes(
                site=connector.site,
                document_type=connector.document_type,
                source=DOCUMENT_SOURCE_FOR_KIND.get(connector.kind, DocumentSource.API),
                filename=incoming.filename,
                content_type=incoming.content_type,
                binary=incoming.data,
                metadata={**incoming.metadata, "connector_id": str(connector.id), "connector_name": connector.name},
                external_ref=incoming.external_ref,
            )
        except Exception as exc:
            all_stored = False
            if len(result["errors"]) < MAX_ERRORS_KEPT:
                result["errors"].append({"filename": incoming.filename, "detail": str(exc)[:500]})
            continue

        result["created"] += 1
        row = {"document_id": str(document.id), "filename": document.filename, "read": "no"}
        structured = carries_structured_invoice(incoming.data)
        if structured or use_ai:
            _read(document, structured=structured, result=result, row=row)
        else:
            result["not_read"] += 1
        if len(result["documents"]) < 100:
            result["documents"].append(row)
    return all_stored


def read_pending_documents(connector: InvoiceConnector, *, limit: int, result: dict) -> None:
    """Read with the AI the plain PDFs this connector brought and nobody read yet (automatic run)."""
    pending = (
        IntegrationDocument.objects.filter(
            site=connector.site,
            status=DocumentStatus.UPLOADED,
            metadata__connector_id=str(connector.id),
        )
        .order_by("created_at")[: max(1, limit)]
    )
    for document in pending:
        row = {"document_id": str(document.id), "filename": document.filename, "read": "no"}
        _read(document, structured=False, result=result, row=row)
        if len(result["documents"]) < 100:
            result["documents"].append(row)


def run_connector(connector: InvoiceConnector, *, limit: int = 25, allow_ai: bool = True) -> dict:
    """Pull new documents (mailbox) or, for a dedicated address, read the PDFs still waiting (AI)."""
    if not _claim(connector):
        raise ConnectorBusy("Questo connettore è già in esecuzione.")

    result = _empty_result()
    try:
        cls = connector_class(connector.kind)
        config = cls.clean_config(connector.config)
        use_ai = allow_ai and bool(config.get("ai_for_pdf", True))
        if not cls.can_fetch:
            if use_ai:
                read_pending_documents(connector, limit=min(limit, PENDING_READ_LIMIT), result=result)
            status = ConnectorRunStatus.PARTIAL if result["read_failed"] else ConnectorRunStatus.OK
            _finish(connector, status=status, result=result)
            return result
        secret = secret_from_env(connector.secret_env) if cls.needs_secret else ""
        batch = cls(config, secret).fetch(dict(connector.cursor or {}), limit)
    except (ConnectorError, ValueError) as exc:
        _finish(connector, status=ConnectorRunStatus.ERROR, result=result, error=str(exc))
        return result
    except Exception as exc:  # Unknown failure at the source: keep the cursor, report it.
        _finish(connector, status=ConnectorRunStatus.ERROR, result=result, error=f"Errore imprevisto: {exc}")
        return result

    result["skipped_messages"] = batch.skipped[:MAX_ERRORS_KEPT]
    result["has_more"] = batch.has_more
    all_stored = register_files(connector, batch.files, use_ai=use_ai, result=result)

    # Move the cursor only when every file was stored: otherwise the same messages are read again next
    # time, and the files already stored are recognised as duplicates.
    status = ConnectorRunStatus.PARTIAL if (not all_stored or result["read_failed"]) else ConnectorRunStatus.OK
    error = "" if all_stored else "Alcuni file non sono stati salvati: verranno ripresi al prossimo giro."
    _finish(connector, status=status, result=result, error=error, cursor=batch.cursor if all_stored else None)
    return result


def find_inbound_connector(recipient: str) -> InvoiceConnector | None:
    local_part, _, domain = str(recipient or "").strip().lower().partition("@")
    if not local_part or domain != inbound_domain():
        return None
    return (
        InvoiceConnector.objects.select_related("site")
        .filter(kind=ConnectorKind.INBOUND_EMAIL, enabled=True, inbound_local_part=local_part)
        .first()
    )


def receive_inbound_message(connector: InvoiceConnector, raw_message: bytes) -> dict:
    """A message arrived at the dedicated address (signature already checked by the webhook).

    Raises on storage failure so that the webhook answers with an error and the Worker keeps the message
    (fallback mailbox); otherwise the result of the message is saved as the connector's last result.
    """
    config = InboundEmailConnector.clean_config(connector.config)
    message = email.message_from_bytes(raw_message, policy=policy.default)
    result = _empty_result()
    files, reason = files_from_message(
        message,
        ref_prefix=f"inbound:{sha256_of(raw_message)[:16]}",
        allowed_senders=config["allowed_senders"],
        max_bytes=config["max_file_mb"] * 1024 * 1024,
        extra_metadata={"source_app": "inbound_email"},
    )
    if reason:
        result["skipped_messages"] = [
            {
                "uid": 0,
                "from": str(message.get("From") or "")[:200],
                "subject": str(message.get("Subject") or "")[:200],
                "reason": reason,
            }
        ]
    # No AI here: the webhook must answer within seconds. Plain PDFs are read by the automatic run.
    all_stored = register_files(connector, files, use_ai=False, result=result)
    status = ConnectorRunStatus.OK if all_stored and not result["read_failed"] else ConnectorRunStatus.PARTIAL
    _finish(
        connector,
        status=status,
        result=result,
        error="" if all_stored else "Alcuni allegati non sono stati salvati: il messaggio è stato rimandato alla casella di riserva.",
    )
    if not all_stored:
        raise RuntimeError("storage failed")
    return result
