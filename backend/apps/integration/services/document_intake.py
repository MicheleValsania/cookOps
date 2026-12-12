"""Single entry point for purchase documents coming into CookOps, whatever the source.

Upload, Drive, Traccia and the invoice connectors (e-mail today, accounting platforms later) all end
here: the file is fingerprinted, stored, and read (structured e-invoice first, AI only for a plain PDF).
"""

from __future__ import annotations

import hashlib

from apps.core.models import Site
from apps.integration.models import DocumentExtraction, DocumentStatus, IntegrationDocument
from apps.integration.services import einvoice
from apps.integration.services.claude_extractor import run_claude_extraction
from apps.integration.services.document_storage import persist_document_binary


def sha256_of(binary: bytes) -> str:
    return hashlib.sha256(binary).hexdigest()


def find_document_by_content(organization_id, content_sha256: str) -> IntegrationDocument | None:
    if not content_sha256:
        return None
    return (
        IntegrationDocument.objects.filter(site__organization_id=organization_id, content_sha256=content_sha256)
        .order_by("created_at")
        .first()
    )


def carries_structured_invoice(binary: bytes) -> bool:
    """True for a Factur-X PDF or a CII/UBL XML: reading it is exact and costs nothing."""
    try:
        return einvoice.find_invoice_xml(binary) is not None
    except Exception:  # A damaged PDF is simply not a structured invoice here.
        return False


def create_document_from_bytes(
    *,
    site: Site,
    document_type: str,
    source: str,
    filename: str,
    content_type: str,
    binary: bytes,
    metadata: dict | None = None,
    external_ref: str | None = None,
) -> IntegrationDocument:
    content_sha256 = sha256_of(binary)
    # metadata.file_sha256 is what the invoice duplicate check at recording time reads (as for uploads).
    document = IntegrationDocument.objects.create(
        site=site,
        document_type=document_type,
        source=source,
        filename=filename[:255],
        content_type=(content_type or "application/octet-stream")[:128],
        file_size=len(binary),
        status=DocumentStatus.UPLOADED,
        metadata={**dict(metadata or {}), "file_sha256": content_sha256},
        content_sha256=content_sha256,
        external_ref=(external_ref or None) and external_ref[:255],
    )
    return persist_document_binary(
        document=document,
        filename=document.filename,
        content_type=document.content_type,
        binary=binary,
    )


def extract_and_store(document: IntegrationDocument) -> DocumentExtraction:
    """Read the document and keep the result as a new extraction; the document status follows it."""
    result = run_claude_extraction(document)
    extraction = DocumentExtraction.objects.create(
        document=document,
        extractor_name=result.extractor_name,
        extractor_version=result.extractor_version,
        status=result.status,
        raw_payload=result.raw_payload,
        normalized_payload=result.normalized_payload,
        confidence=result.confidence,
        error_message=result.error_message,
    )
    document.status = DocumentStatus.EXTRACTED if result.status == "succeeded" else DocumentStatus.FAILED
    document.save(update_fields=["status", "updated_at"])
    return extraction
