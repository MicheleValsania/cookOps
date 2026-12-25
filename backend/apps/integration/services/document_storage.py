from __future__ import annotations

from django.conf import settings
from django.core.files.base import ContentFile

from apps.integration.models import IntegrationDocument
from apps.integration.services.drive_client import DriveClient, DriveClientError


def _metadata_copy(document: IntegrationDocument) -> dict:
    return document.metadata.copy() if isinstance(document.metadata, dict) else {}


def drive_storage_enabled() -> bool:
    return bool(
        settings.GOOGLE_DRIVE_UPLOAD_FOLDER_ID
        and settings.GOOGLE_DRIVE_OAUTH_CLIENT_ID
        and settings.GOOGLE_DRIVE_OAUTH_CLIENT_SECRET
        and settings.GOOGLE_DRIVE_OAUTH_REFRESH_TOKEN
    )


def resolve_drive_folder_id_for_document_type(document_type: str) -> str:
    normalized = str(document_type or "").strip()
    if normalized == "invoice":
        return settings.GOOGLE_DRIVE_INVOICES_FOLDER_ID or settings.GOOGLE_DRIVE_UPLOAD_FOLDER_ID
    if normalized == "goods_receipt":
        return settings.GOOGLE_DRIVE_GOODS_RECEIPTS_FOLDER_ID or settings.GOOGLE_DRIVE_UPLOAD_FOLDER_ID
    return settings.GOOGLE_DRIVE_LABELS_FOLDER_ID or settings.GOOGLE_DRIVE_UPLOAD_FOLDER_ID


def persist_document_binary(
    *,
    document: IntegrationDocument,
    filename: str,
    content_type: str,
    binary: bytes,
    metadata_updates: dict | None = None,
) -> IntegrationDocument:
    metadata = _metadata_copy(document)
    if isinstance(metadata_updates, dict):
        metadata.update(metadata_updates)

    if drive_storage_enabled():
        target_folder_id = resolve_drive_folder_id_for_document_type(document.document_type)
        client = DriveClient(folder_id=target_folder_id)
        uploaded = client.upload_file(filename=filename, binary=binary, content_type=content_type)
        metadata.update(
            {
                "storage_provider": "google_drive",
                "storage_drive_file_id": str(uploaded.get("id") or "").strip(),
                "storage_drive_link": str(uploaded.get("webViewLink") or "").strip(),
                "storage_drive_folder_id": target_folder_id,
                "storage_mime_type": content_type,
            }
        )
        document.metadata = metadata
        document.storage_path = f"gdrive://{metadata['storage_drive_file_id']}/{filename}"
        document.save(update_fields=["metadata", "storage_path", "updated_at"])
        return document

    document.file.save(filename, ContentFile(binary), save=False)
    document.storage_path = document.file.name
    document.metadata = metadata
    document.save(update_fields=["file", "storage_path", "metadata", "updated_at"])
    return document


def link_document_to_existing_drive_file(
    *,
    document: IntegrationDocument,
    filename: str,
    content_type: str,
    drive_file_id: str,
    drive_link: str = "",
    drive_folder_id: str = "",
    metadata_updates: dict | None = None,
) -> IntegrationDocument:
    metadata = _metadata_copy(document)
    if isinstance(metadata_updates, dict):
        metadata.update(metadata_updates)

    metadata.update(
        {
            "storage_provider": "google_drive",
            "storage_drive_file_id": str(drive_file_id or "").strip(),
            "storage_drive_link": str(drive_link or "").strip(),
            "storage_drive_folder_id": str(drive_folder_id or "").strip()
            or resolve_drive_folder_id_for_document_type(document.document_type),
            "storage_mime_type": content_type,
        }
    )
    document.metadata = metadata
    document.storage_path = f"gdrive://{metadata['storage_drive_file_id']}/{filename}"
    document.save(update_fields=["metadata", "storage_path", "updated_at"])
    return document


def read_document_bytes(document: IntegrationDocument) -> tuple[bytes, str]:
    metadata = _metadata_copy(document)
    drive_file_id = str(metadata.get("storage_drive_file_id") or metadata.get("drive_file_id") or "").strip()
    if drive_file_id:
        client = DriveClient(
            folder_id=str(metadata.get("storage_drive_folder_id") or settings.GOOGLE_DRIVE_FOLDER_ID).strip()
            or resolve_drive_folder_id_for_document_type(document.document_type)
        )
        headers, binary = client.download_file(drive_file_id)
        content_type = (headers.get("Content-Type") or document.content_type or "application/octet-stream").strip()
        return binary, content_type

    if document.file:
        try:
            document.file.open("rb")
            try:
                return document.file.read(), (document.content_type or "application/octet-stream").strip()
            finally:
                document.file.close()
        except FileNotFoundError:
            return b"", (document.content_type or "application/octet-stream").strip()

    return b"", (document.content_type or "application/octet-stream").strip()


def _drive_file_still_used(document: IntegrationDocument, drive_file_id: str) -> bool:
    others = IntegrationDocument.objects.exclude(pk=document.pk)
    return (
        others.filter(metadata__storage_drive_file_id=drive_file_id).exists()
        or others.filter(metadata__drive_file_id=drive_file_id).exists()
    )


def delete_document_binary(document: IntegrationDocument) -> None:
    """Remove the stored original of a document that is being deleted.

    The Drive file is removed only when CookOps uploaded it and no other document points to it. A file imported
    from the person's own Drive folder (metadata.drive_file_id) is their original and is never removed; and two
    duplicates of one import share the same file, so deleting one must not take the other's PDF away.
    """
    metadata = _metadata_copy(document)
    drive_file_id = str(metadata.get("storage_drive_file_id") or "").strip()
    imported_from_drive = bool(str(metadata.get("drive_file_id") or "").strip())
    if drive_file_id and not imported_from_drive and not _drive_file_still_used(document, drive_file_id):
        try:
            client = DriveClient(folder_id=str(metadata.get("storage_drive_folder_id") or settings.GOOGLE_DRIVE_UPLOAD_FOLDER_ID).strip())
            client.delete_file(drive_file_id)
        except DriveClientError:
            pass

    if document.file:
        document.file.delete(save=False)
