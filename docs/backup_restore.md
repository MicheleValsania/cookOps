# Database backup and restore

Railway's Postgres has no automatic backup on the current plan. CookOps makes its own: every night the
`cookops-cron` service runs `python manage.py backup_database` (last step of `backend/railway/run-daily-cron.sh`).

## What is saved, and where

- Every table as Django fixtures (`dumpdata --natural-foreign --natural-primary`), gzip-compressed:
  `cookops-db-YYYYMMDD-HHMM.json.gz` (time of Paris).
- Left out, because `migrate` rebuilds them: content types, permissions, sessions, admin log.
- Document files (invoice PDFs, label photos) are not in the database: they are stored in Google Drive.
- Folder: `GOOGLE_DRIVE_BACKUP_FOLDER_ID` (Railway variable of the **cookops-cron** service). Use a private
  folder of its own: a backup holds invoices, prices, staff names and password hashes.
- The last 30 backups are kept (`--keep`); older `cookops-db-*` files are deleted, other files of the folder
  are never touched.
- Without the variable the command fails: the cron run turns red, so a missing backup is visible.

Why not `pg_dump`: it must be at least the server's version (Postgres 18) and is not in the app image.
`dumpdata` needs only the app. A manual `pg_dump` from a PC (see the 17/12/2026 backup) remains a good
complement before risky operations.

## Set up (once)

1. In Google Drive (the account CookOps already uses), create a private folder, e.g. `CookOps backups`.
2. Copy its id from the URL (the part after `/folders/`).
3. Railway › cookops-cron › Variables: `GOOGLE_DRIVE_BACKUP_FOLDER_ID=<id>`. The Drive OAuth variables
   (`GOOGLE_DRIVE_OAUTH_*`) must be present on that service too.
4. Check it once by hand: `railway ssh` into cookops-cron (or cookOps) and run
   `/app/.venv/bin/python manage.py backup_database`; the file must appear in the folder.

## Restore

Always restore into an **empty** database first (a new Railway Postgres, or a local one), check, then switch.

```bash
# 1. Point DATABASE_URL to the empty database, then create the tables
python manage.py migrate
# 2. Remove the rows that migrations create (default organization, site…): they would clash with the backup
python manage.py flush --no-input
# 3. Load the backup (loaddata reads .json.gz directly and resets the Postgres sequences)
python manage.py loaddata cookops-db-YYYYMMDD-HHMM.json.gz
```

Then compare a few counts with what you expect (suppliers, invoices, lots) before pointing the web service to
the restored database. Tested on 20/12/2026: dump of a working database, `migrate` + `flush` + `loaddata` into a
new one, the same number of rows in every table.

Backups are made with the code of the day: restore with the same version of CookOps (or a later one, after
`migrate`), not an older one.
