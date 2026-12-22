#!/usr/bin/env bash
set -euo pipefail

# Reception photos from the phone left unread (web process restarted, AI down): read them first.
python manage.py read_reception_documents --limit 50
# Invoice connectors (mailbox…). Railway cron, e.g. every hour from 6 to 22 Paris time: "0 5-21 * * *" (UTC).
python manage.py run_invoice_connectors --limit 50
