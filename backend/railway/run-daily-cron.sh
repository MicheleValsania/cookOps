#!/usr/bin/env bash
set -euo pipefail

# Daily jobs. Railway cron runs in UTC: "0 2 * * *" = 03:00/04:00 in Paris.
python manage.py generate_cleaning_schedules --horizon-days 14
