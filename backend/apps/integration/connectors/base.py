"""Contract shared by every invoice connector.

A connector only *fetches files* from its source. Everything after that (fingerprint, duplicate check,
storage, reading the e-invoice, supplier matching, review, recording) is common and lives in
services/document_intake.py and services/invoice_connectors.py. Adding Sage or Pennylane later means
writing one more `fetch`, nothing else.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field

SECRET_ENV_PREFIX = "COOKOPS_CONNECTOR_SECRET_"
MAX_FILE_BYTES_DEFAULT = 20 * 1024 * 1024


class ConnectorError(Exception):
    """The source could not be read (bad settings, refused login, unreachable server)."""


@dataclass
class IncomingFile:
    filename: str
    content_type: str
    data: bytes
    external_ref: str
    metadata: dict = field(default_factory=dict)


@dataclass
class FetchBatch:
    files: list[IncomingFile]
    # Where to start next time. Saved only after the files have been registered.
    cursor: dict
    # Items read at the source but not turned into files (no attachment, sender not allowed…).
    skipped: list[dict] = field(default_factory=list)
    # True when the source still has items beyond the limit of this run.
    has_more: bool = False


def secret_from_env(secret_env: str) -> str:
    name = str(secret_env or "").strip()
    if not name:
        raise ConnectorError("Nome della variabile segreta mancante.")
    if not name.startswith(SECRET_ENV_PREFIX) or not name.replace("_", "").isalnum() or not name.isupper():
        raise ConnectorError(f"La variabile segreta deve chiamarsi {SECRET_ENV_PREFIX}… (maiuscole, cifre, _).")
    value = os.environ.get(name, "")
    if not value:
        raise ConnectorError(f"Variabile {name} non impostata sul server.")
    return value


class BaseConnector:
    kind: str = ""
    # False for sources that push documents to CookOps (dedicated address): nothing secret to read.
    needs_secret: bool = True
    # False for sources that push documents: there is nothing to fetch.
    can_fetch: bool = True

    def __init__(self, config: dict, secret: str):
        self.config = dict(config or {})
        self.secret = secret

    @classmethod
    def clean_config(cls, config: dict) -> dict:
        """Validated copy of the settings; raises ValueError with a readable message."""
        raise NotImplementedError

    def fetch(self, cursor: dict, limit: int) -> FetchBatch:
        raise NotImplementedError
