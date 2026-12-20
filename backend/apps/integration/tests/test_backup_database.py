import gzip
import json
import tempfile
from pathlib import Path
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings

from apps.catalog.models import Supplier
from apps.core.models import Site
from apps.integration.management.commands.backup_database import backup_filename, dump_database


class BackupDatabaseTests(TestCase):
    def setUp(self):
        self.site = Site.objects.create(name="Backup Site", code="BKP")
        self.supplier = Supplier.objects.create(name="AEM backup")

    def test_dump_is_gzip_json_and_restores(self):
        binary = dump_database()
        rows = json.loads(gzip.decompress(binary))
        models = {row["model"] for row in rows}
        self.assertIn("core.site", models)
        self.assertNotIn("contenttypes.contenttype", models)

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "backup.json.gz"
            path.write_bytes(binary)
            Supplier.objects.filter(pk=self.supplier.pk).delete()
            Site.objects.filter(pk=self.site.pk).delete()
            call_command("loaddata", str(path), verbosity=0)
        self.assertTrue(Site.objects.filter(pk=self.site.pk, code="BKP").exists())
        self.assertTrue(Supplier.objects.filter(pk=self.supplier.pk, name="AEM backup").exists())

    def test_name_sorts_by_date(self):
        self.assertRegex(backup_filename(), r"^cookops-db-\d{8}-\d{4}\.json\.gz$")

    @override_settings(GOOGLE_DRIVE_BACKUP_FOLDER_ID="")
    def test_without_folder_the_command_fails_visibly(self):
        with self.assertRaises(CommandError):
            call_command("backup_database", verbosity=0)

    @override_settings(GOOGLE_DRIVE_BACKUP_FOLDER_ID="backup-folder")
    def test_upload_then_keep_only_the_last_backups(self):
        existing = [
            {"id": f"id{i}", "name": f"cookops-db-202612{i:02d}-0300.json.gz", "createdTime": f"2026-12-{i:02d}T03:00:00Z"}
            for i in range(1, 6)
        ] + [{"id": "other", "name": "facture.pdf", "createdTime": "2026-12-01T00:00:00Z"}]
        with patch("apps.integration.management.commands.backup_database.DriveClient") as client_class:
            client = client_class.return_value
            client.upload_file.return_value = {"id": "new"}
            client.iter_folder_files.return_value = existing
            call_command("backup_database", "--keep", "3", verbosity=0)
        client_class.assert_called_with(folder_id="backup-folder")
        self.assertEqual(client.upload_file.call_args.kwargs["content_type"], "application/gzip")
        deleted = sorted(call.args[0] for call in client.delete_file.call_args_list)
        self.assertEqual(deleted, ["id1", "id2"])  # the 3 newest kept; the other file never touched
