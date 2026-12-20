#!/usr/bin/env bash
set -euo pipefail

# Daily jobs. Railway cron runs in UTC: "0 2 * * *" = 03:00/04:00 in Paris.
python manage.py generate_cleaning_schedules --horizon-days 14
# Kitchen app (apps.traccia): expiry alerts due today become "sent"; alerts of closed lots are resolved.
python manage.py process_alerts
# Database backup to Drive (GOOGLE_DRIVE_BACKUP_FOLDER_ID), last: a failure here does not stop the jobs above.
python manage.py backup_database
