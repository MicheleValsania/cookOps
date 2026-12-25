from __future__ import annotations

import time
import hashlib
import logging
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import timedelta

from django.conf import settings
from django.db import connection
from django.utils import timezone

from apps.core.models import Site
from apps.integration.import_batches import complete_batch, fail_batch, start_batch
from apps.integration.models import IntegrationDocument, IntegrationImportBatch
from apps.integration.services import background
from apps.integration.services.document_intake import extract_and_store, find_document_by_content, sha256_of
from apps.integration.services.document_storage import (
    link_document_to_existing_drive_file,
    resolve_drive_folder_id_for_document_type,
)
from apps.integration.services.drive_client import DriveClient, DriveClientError


logger = logging.getLogger(__name__)


def _document_exists_for_drive_file(site: Site, drive_file_id: str) -> bool:
    return IntegrationDocument.objects.filter(site=site).filter(
        metadata__drive_file_id=drive_file_id
    ).exists() or IntegrationDocument.objects.filter(site=site).filter(
        metadata__storage_drive_file_id=drive_file_id
    ).exists()


@dataclass
class DriveImportResult:
    site: str
    folder_id: str
    document_type: str
    scanned_count: int
    created_count: int
    skipped_existing: int
    skipped_invalid: int
    error_count: int
    extracted_count: int
    created: list[dict]
    errors: list[dict]
    busy: bool = False  # another import of the folder was running: nothing done

    def as_dict(self) -> dict:
        return {
            "site": self.site,
            "folder_id": self.folder_id,
            "document_type": self.document_type,
            "scanned_count": self.scanned_count,
            "created_count": self.created_count,
            "skipped_existing": self.skipped_existing,
            "skipped_invalid": self.skipped_invalid,
            "error_count": self.error_count,
            "extracted_count": self.extracted_count,
            "created": self.created,
            "errors": self.errors,
            "busy": self.busy,
        }


def _create_drive_document(
    *,
    site: Site,
    document_type: str,
    filename: str,
    content_type: str,
    file_size: int | None,
    metadata: dict,
    content_sha256: str | None = None,
):
    document = IntegrationDocument.objects.create(
        site=site,
        document_type=document_type,
        source="drive",
        filename=filename,
        content_type=content_type,
        file_size=file_size,
        status="uploaded",
        metadata=metadata,
        content_sha256=content_sha256,
    )
    return link_document_to_existing_drive_file(
        document=document,
        filename=filename,
        content_type=content_type,
        drive_file_id=str(metadata.get("drive_file_id") or "").strip(),
        drive_link=str(metadata.get("drive_link") or "").strip(),
        drive_folder_id=str(metadata.get("drive_folder_id") or "").strip(),
    )


_local_import_locks: dict[str, threading.Lock] = {}
_local_import_locks_guard = threading.Lock()


@contextmanager
def _folder_import_lock(folder_id: str):
    """True when this process may import the folder now, False when another import of it is running.

    Imports can start from several places at once: the worker thread of each gunicorn process, the import
    started from CookOps, the sync command. Two of them scanning the same folder each saw a file as new and
    created it twice (the duplicates sharing one Drive file). On PostgreSQL an advisory lock covers every
    process; elsewhere (tests, local SQLite) a lock of this process.
    """
    key = f"drive-import:{folder_id}"
    if connection.vendor == "postgresql":
        lock_id = int.from_bytes(hashlib.sha256(key.encode()).digest()[:8], "big", signed=True)
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_try_advisory_lock(%s)", [lock_id])
            acquired = bool(cursor.fetchone()[0])
        try:
            yield acquired
        finally:
            if acquired:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_advisory_unlock(%s)", [lock_id])
        return
    with _local_import_locks_guard:
        lock = _local_import_locks.setdefault(key, threading.Lock())
    acquired = lock.acquire(blocking=False)
    try:
        yield acquired
    finally:
        if acquired:
            lock.release()


def import_drive_assets_for_site(
    *,
    site: Site,
    limit: int = 80,
    folder_id: str = "",
    document_type: str = "label_capture",
    auto_extract: bool = True,
    read_later: bool = False,
    progress=None,
) -> DriveImportResult:
    """Bring the new files of a Drive folder in as documents, one import of a folder at a time.

    When another import of the same folder is running, nothing is done (busy=True): it brings the files.
    """
    effective_folder_id = folder_id.strip() or resolve_drive_folder_id_for_document_type(document_type)
    with _folder_import_lock(effective_folder_id) as acquired:
        if not acquired:
            logger.info("Drive import of folder %s skipped: another import of it is running", effective_folder_id)
            return DriveImportResult(
                site=str(site.id), folder_id=effective_folder_id, document_type=document_type, scanned_count=0,
                created_count=0, skipped_existing=0, skipped_invalid=0, error_count=0, extracted_count=0,
                created=[], errors=[], busy=True,
            )
        return _import_folder(
            site=site, limit=limit, folder_id=effective_folder_id, document_type=document_type,
            auto_extract=auto_extract, read_later=read_later, progress=progress,
        )


def _import_folder(
    *,
    site: Site,
    limit: int,
    folder_id: str,
    document_type: str,
    auto_extract: bool,
    read_later: bool,
    progress,
) -> DriveImportResult:
    """Bring the new files of a Drive folder in as documents.

    auto_extract reads each file at once (cron, where nothing waits); read_later leaves each one to the
    background reading queue instead (the import started from CookOps), marked auto_read so cron picks up what
    a restart interrupts. progress(result) is called after each file.
    """
    effective_folder_id = folder_id.strip() or resolve_drive_folder_id_for_document_type(document_type)
    client = DriveClient(folder_id=effective_folder_id)
    scan_limit = max(limit, int(getattr(settings, "DRIVE_IMPORT_SCAN_LIMIT", 2000) or 2000))

    created: list[dict] = []
    errors: list[dict] = []
    skipped_existing = 0
    skipped_invalid = 0
    extracted_count = 0
    scanned_count = 0

    for row in client.iter_folder_files(limit=scan_limit):
        scanned_count += 1
        if not isinstance(row, dict):
            skipped_invalid += 1
            continue
        drive_file_id = str(row.get("id") or "").strip()
        if not drive_file_id:
            skipped_invalid += 1
            continue
        if _document_exists_for_drive_file(site, drive_file_id):
            skipped_existing += 1
            continue

        try:
            headers, binary = client.download_file(drive_file_id)
            # The same PDF may already be in CookOps through another way (e-mail, upload, a copy of the file on
            # Drive): same rule as the e-mail connectors, one document per content in the organization.
            if find_document_by_content(site.organization_id, sha256_of(binary)):
                skipped_existing += 1
                continue
            content_type = (headers.get("Content-Type") or row.get("mimeType") or "application/octet-stream").strip()
            filename = str(row.get("name") or f"{drive_file_id}.bin").strip() or f"{drive_file_id}.bin"
            metadata = {
                "drive_file_id": drive_file_id,
                "drive_link": row.get("webViewLink") or "",
                "drive_folder_id": client.folder_id,
                "mime_type": row.get("mimeType") or content_type,
                "drive_created_at": row.get("createdTime"),
                "drive_modified_at": row.get("modifiedTime"),
                "source_app": "drive",
                **({"auto_read": True} if read_later else {}),
            }
            document = _create_drive_document(
                site=site,
                document_type=document_type,
                filename=filename,
                content_type=content_type,
                file_size=len(binary),
                metadata={**metadata, "file_sha256": sha256_of(binary)},
                content_sha256=sha256_of(binary),
            )
            created_row = {
                "document_id": str(document.id),
                "drive_file_id": drive_file_id,
                "filename": filename,
                "extraction_status": "skipped",
            }
            if read_later:
                from apps.traccia.reception import schedule_reading

                created_row["extraction_status"] = "queued"
                schedule_reading(document.id)
            elif auto_extract:
                extraction = extract_and_store(document)
                created_row["extraction_id"] = str(extraction.id)
                created_row["extraction_status"] = extraction.status
                if extraction.error_message:
                    created_row["extraction_error"] = extraction.error_message
                if extraction.status == "succeeded":
                    extracted_count += 1
            created.append(created_row)
            if len(created) >= limit:
                break
        except DriveClientError as exc:
            errors.append({"drive_file_id": drive_file_id, "detail": exc.payload})
        if progress is not None:
            progress({"scanned_count": scanned_count, "created_count": len(created), "skipped_existing": skipped_existing,
                      "error_count": len(errors)})

    return DriveImportResult(
        site=str(site.id),
        folder_id=client.folder_id,
        document_type=document_type,
        scanned_count=scanned_count,
        created_count=len(created),
        skipped_existing=skipped_existing,
        skipped_invalid=skipped_invalid,
        error_count=len(errors),
        extracted_count=extracted_count,
        created=created,
        errors=errors,
    )


# --- import started from CookOps: answered at once, run in the background --------------------------------------

RUNNING_FOR_AT_MOST = timedelta(minutes=30)


def batch_body(batch: IntegrationImportBatch) -> dict:
    """What the page shows of an import: its state, the counts so far, the final summary when done."""
    result = batch.result or {}
    return {
        "batch_id": str(batch.id),
        "status": batch.status,
        "started_at": batch.started_at.isoformat() if batch.started_at else None,
        "finished_at": batch.finished_at.isoformat() if batch.finished_at else None,
        **(result.get("data") or {}),
        **({"errors_detail": result["errors"]} if result.get("errors") else {}),
    }


def running_import(organization_id, site: Site) -> IntegrationImportBatch | None:
    """An import of this site still running (one at a time: two would bring the same files twice)."""
    return (
        IntegrationImportBatch.objects.filter(
            organization_id=organization_id,
            source="drive",
            import_type="asset_import",
            status=IntegrationImportBatch.Status.STARTED,
            payload__site=str(site.id),
            started_at__gte=timezone.now() - RUNNING_FOR_AT_MOST,
        )
        .order_by("-started_at")
        .first()
    )


def run_import_batch(batch_id: str, site_id: str, limit: int, folder_id: str, document_type: str) -> None:
    batch = IntegrationImportBatch.objects.get(id=batch_id)
    site = Site.objects.get(id=site_id)
    last_saved = [0.0]

    def progress(counts: dict) -> None:
        now = time.monotonic()
        if now - last_saved[0] < 2:
            return
        last_saved[0] = now
        IntegrationImportBatch.objects.filter(id=batch_id, status=IntegrationImportBatch.Status.STARTED).update(
            result={"status_code": 202, "data": counts}, updated_at=timezone.now()
        )

    try:
        result = import_drive_assets_for_site(
            site=site, limit=limit, folder_id=folder_id, document_type=document_type, auto_extract=False, read_later=True, progress=progress
        )
    except DriveClientError as exc:
        fail_batch(batch, exc.status_code, exc.payload)
        return
    except Exception as exc:
        fail_batch(batch, 500, {"detail": str(exc)[:500]})
        raise
    complete_batch(batch, 201, result.as_dict())


def start_import(*, organization_id, site: Site, limit: int, folder_id: str, document_type: str, idempotency_key: str):
    """(batch, started): the import running for this site, or a new one sent to the background."""
    running = running_import(organization_id, site)
    if running is not None:
        return running, False
    batch = start_batch(
        organization_id,
        "drive",
        "asset_import",
        idempotency_key,
        {"site": str(site.id), "folder_id": folder_id, "limit": limit, "document_type": document_type},
    )
    background.submit("drive-import", run_import_batch, str(batch.id), str(site.id), limit, folder_id, document_type)
    return batch, True
