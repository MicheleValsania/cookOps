"""Run invoice connectors: fetch files from the source, then the common intake (duplicates, storage, reading).

Nothing is recorded as an invoice here: documents arrive in Acquisti ready for review, as an upload would.
"""

from __future__ import annotations

from datetime import timedelta

from django.db.models import Q
from django.utils import timezone

from apps.integration.connectors.base import BaseConnector, ConnectorError, secret_from_env
from apps.integration.connectors.email_imap import EmailImapConnector
from apps.integration.models import ConnectorKind, ConnectorRunStatus, DocumentSource, InvoiceConnector
from apps.integration.services.document_intake import (
    carries_structured_invoice,
    create_document_from_bytes,
    extract_and_store,
    find_document_by_content,
    sha256_of,
)

CONNECTOR_CLASSES: dict[str, type[BaseConnector]] = {
    ConnectorKind.EMAIL_IMAP: EmailImapConnector,
}
DOCUMENT_SOURCE_FOR_KIND = {
    ConnectorKind.EMAIL_IMAP: DocumentSource.EMAIL,
}
# A run that crashed without finishing does not block the connector for ever.
STALE_RUN_AFTER = timedelta(minutes=30)
MAX_ERRORS_KEPT = 20


class ConnectorBusy(Exception):
    pass


def connector_class(kind: str) -> type[BaseConnector]:
    try:
        return CONNECTOR_CLASSES[kind]
    except KeyError:
        raise ValueError(f"Tipo di connettore sconosciuto: {kind}") from None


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


def run_connector(connector: InvoiceConnector, *, limit: int = 25, allow_ai: bool = True) -> dict:
    """Fetch new documents of one connector. `allow_ai=False` leaves plain PDFs unread (fast, for a button)."""
    if not _claim(connector):
        raise ConnectorBusy("Questo connettore è già in esecuzione.")

    result = {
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
    try:
        cls = connector_class(connector.kind)
        config = cls.clean_config(connector.config)
        secret = secret_from_env(connector.secret_env)
        batch = cls(config, secret).fetch(dict(connector.cursor or {}), limit)
    except (ConnectorError, ValueError) as exc:
        _finish(connector, status=ConnectorRunStatus.ERROR, result=result, error=str(exc))
        return result
    except Exception as exc:  # Unknown failure at the source: keep the cursor, report it.
        _finish(connector, status=ConnectorRunStatus.ERROR, result=result, error=f"Errore imprevisto: {exc}")
        return result

    result["skipped_messages"] = batch.skipped[:MAX_ERRORS_KEPT]
    result["has_more"] = batch.has_more
    organization_id = connector.site.organization_id
    use_ai = allow_ai and bool(config.get("ai_for_pdf", True))
    registration_failed = False

    for incoming in batch.files:
        try:
            content_sha256 = sha256_of(incoming.data)
            if find_document_by_content(organization_id, content_sha256):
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
            registration_failed = True
            if len(result["errors"]) < MAX_ERRORS_KEPT:
                result["errors"].append({"filename": incoming.filename, "detail": str(exc)[:500]})
            continue

        result["created"] += 1
        row = {"document_id": str(document.id), "filename": document.filename, "read": "no"}
        structured = carries_structured_invoice(incoming.data)
        if structured or use_ai:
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
        else:
            result["not_read"] += 1
        if len(result["documents"]) < 100:
            result["documents"].append(row)

    # Move the cursor only when every file was stored: otherwise the same messages are read again next
    # time, and the files already stored are recognised as duplicates.
    new_cursor = None if registration_failed else batch.cursor
    status = ConnectorRunStatus.PARTIAL if (registration_failed or result["read_failed"]) else ConnectorRunStatus.OK
    error = "Alcuni file non sono stati salvati: verranno ripresi al prossimo giro." if registration_failed else ""
    _finish(connector, status=status, result=result, error=error, cursor=new_cursor)
    return result
