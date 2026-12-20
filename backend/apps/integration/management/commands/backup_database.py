"""Daily backup of the database to a Google Drive folder (Railway's Postgres has no automatic backup on our plan).

What: every table, as Django fixtures (``dumpdata``), compressed: cookops-db-YYYYMMDD-HHMM.json.gz.
Why not pg_dump: pg_dump must be at least the server's version (Postgres 18) and is not in the app image;
dumpdata needs nothing more than the app, and ``loaddata`` reads the .json.gz directly (restore steps in
docs/backup_restore.md). Document files (PDFs, photos) are already stored in Drive, not in the database.

Where: GOOGLE_DRIVE_BACKUP_FOLDER_ID (a folder of its own, private: the dump holds invoices, staff names and
password hashes). The last --keep backups are kept, older ones are deleted. Without the folder the command
fails, so the cron shows that backups are not running.
"""

from __future__ import annotations

import gzip
import io
from datetime import datetime
from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.integration.services.drive_client import DriveClient, DriveClientError

PREFIX = "cookops-db-"
# Rebuilt by `migrate` on the new database, or worthless after a restore.
EXCLUDED = ["contenttypes", "auth.permission", "sessions", "admin.logentry"]


def dump_database() -> bytes:
    """All the data as compressed JSON fixtures."""
    buffer = io.StringIO()
    call_command("dumpdata", natural_foreign=True, natural_primary=True, exclude=EXCLUDED, indent=None, stdout=buffer)
    return gzip.compress(buffer.getvalue().encode("utf-8"))


def backup_filename(moment: datetime | None = None) -> str:
    moment = timezone.localtime(moment or timezone.now())
    return f"{PREFIX}{moment.strftime('%Y%m%d-%H%M')}.json.gz"


class Command(BaseCommand):
    help = "Dump the database (Django fixtures, gzip) to the Google Drive backup folder and keep the last N."

    def add_arguments(self, parser):
        parser.add_argument("--folder-id", default="", help="Drive folder (default: GOOGLE_DRIVE_BACKUP_FOLDER_ID).")
        parser.add_argument("--keep", type=int, default=30, help="Backups kept in the folder (default 30).")
        parser.add_argument("--output", default="", help="Write the backup to this local file instead of Drive.")

    def handle(self, *args, **options):
        binary = dump_database()
        name = backup_filename()

        if options["output"]:
            path = Path(options["output"])
            if path.is_dir():
                path = path / name
            path.write_bytes(binary)
            self.stdout.write(self.style.SUCCESS(f"backup written: {path} ({len(binary)} bytes)"))
            return

        folder_id = (options["folder_id"] or getattr(settings, "GOOGLE_DRIVE_BACKUP_FOLDER_ID", "")).strip()
        if not folder_id:
            raise CommandError("GOOGLE_DRIVE_BACKUP_FOLDER_ID is not set: no backup was made.")
        if options["keep"] < 1:
            raise CommandError("--keep must be at least 1.")

        client = DriveClient(folder_id=folder_id)
        try:
            uploaded = client.upload_file(filename=name, binary=binary, content_type="application/gzip")
        except DriveClientError as exc:
            raise CommandError(f"backup upload failed: {exc}") from exc
        self.stdout.write(self.style.SUCCESS(f"backup uploaded: {name} ({len(binary)} bytes, id {uploaded.get('id')})"))

        # Retention: only our backup files, newest first (the folder may hold other files: never touched).
        try:
            backups = [item for item in client.iter_folder_files() if str(item.get("name", "")).startswith(PREFIX)]
        except DriveClientError as exc:
            self.stderr.write(f"backup kept, but old backups were not listed: {exc}")
            return
        backups.sort(key=lambda item: str(item.get("createdTime", "")), reverse=True)
        for old in backups[options["keep"] :]:
            try:
                client.delete_file(str(old["id"]))
                self.stdout.write(f"old backup deleted: {old.get('name')}")
            except DriveClientError as exc:
                self.stderr.write(f"old backup not deleted ({old.get('name')}): {exc}")
