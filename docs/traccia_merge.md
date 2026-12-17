# Kitchen app (Traccia) merged into CookOps

Decided 17/12/2026 (see the project doc `piano_fusione_traccia_cookops.md`). Window: January 2027, structural
work closed on 28/02/2027 (long-keeping production starts in March, camping opens on 27/03).

## What is in CookOps now
- `apps.traccia` (label `traccia`, tables `traccia_*`): the former Traccia backend — lots, label photos and
  OCR, labels, temperatures and cold points, HACCP tasks, oil checks, non-conformities, audit log.
- Organizations, sites and people are the CookOps ones (`apps.core`): no copies, no "shadow" users.
- Routes: the phone's paths, unchanged, under `/api/traccia/` (e.g. `/api/traccia/auth/me`,
  `/api/traccia/v1/haccp/schedules/`). Access: `apps/traccia/access.py` derives kitchen roles from the CookOps
  role (owner/admin → ADMIN, manager → MANAGER, operator → OPERATOR, viewer → AUDITOR).
- Label photos go to Drive through the CookOps Drive client (`GOOGLE_DRIVE_LABELS_FOLDER_ID`, else
  `GOOGLE_DRIVE_FOLDER_ID`); without Drive settings a fingerprint is kept, as before.
- The phone's inventory screens call the CookOps inventory inside the process.
- Daily cron: `process_alerts` added to `railway/run-daily-cron.sh`.

## Switch (to do together, with the chef)
1. Merge and deploy: the migration only creates empty `traccia_*` tables. `TRACCIA_IN_PROCESS` stays off:
   CookOps screens keep using the separate Traccia service.
2. Railway, CookOps service: copy the OCR settings from the Traccia service if used (`CLAUDE_ENABLED`,
   `CLAUDE_RETRY_*`, `TEMPERATURE_OCR_ALLOW_STUB`, `GOOGLE_DRIVE_STRICT`); `ANTHROPIC_API_KEY` and the Drive
   OAuth settings are already there.
3. Set `TRACCIA_IN_PROCESS=true` on the web service and on the cleaning cron service (it runs
   `generate_cleaning_schedules`, which otherwise still calls Traccia over HTTP): CookOps HACCP screens now read and write `apps.traccia` (same contract,
   no HTTP to Traccia; `TRACCIA_API_BASE_URL` no longer needed).
4. New phone build with `EXPO_PUBLIC_API_BASE=https://api.chefside.fr/api/traccia`.
5. Empty the CookOps test data: `python manage.py reset_test_data` (dry run, shows counts) then, after a
   backup, `--execute --confirm SVUOTA` (test data, and the places and equipment entered for tests). The list is at the top of
   `apps/integration/management/commands/reset_test_data.py`. The Traccia database is not copied (decided
   17/12: nothing to keep there); sites are the CookOps sites. Recreate cold sectors and points (with their
   limits), fryers and label profiles from the CookOps HACCP screens, the cleaning equipment and plans
   (wizard), the inventory sectors and stock points, then run
   `python manage.py generate_cleaning_schedules --horizon-days 14`.
   Then reset the mailbox connectors' read position, otherwise they do not read again the messages whose
   documents were just emptied: `python manage.py shell -c "from apps.integration.models import InvoiceConnector as C;
   C.objects.update(cursor={}, last_run_at=None, last_status='never', last_result={}, last_error='')"`.
   On Railway, run commands with `railway ssh` and `/app/.venv/bin/python` (`python` is not on the PATH).
6. Stop the Traccia service (keep its last backup).

Rollback before step 5: unset `TRACCIA_IN_PROCESS` and reinstall the previous phone build.

## Still to do after the switch (not before 28/02 unless needed)
- Remove the HACCP proxy views and create cleaning tasks directly in the database (no daily sync).
- One lot model (`inventory.Lot` and `traccia.Lot`), one list of places, one product list.
