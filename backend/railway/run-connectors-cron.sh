#!/usr/bin/env bash
set -euo pipefail

# Invoice connectors (mailbox…). Railway cron, e.g. every hour from 6 to 22 Paris time: "0 5-21 * * *" (UTC).
python manage.py run_invoice_connectors --limit 50
