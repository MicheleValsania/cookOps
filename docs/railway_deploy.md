# Railway Deploy Notes

This repo is prepared for a two-service Railway setup, but nothing is activated by default.

## Services to create

### 1. Backend web service

- Root directory: `backend`
- Start command: `bash railway/run-web.sh`
- Public domain: yes

Purpose:

- Django API for CookOps
- normal interactive web traffic

### 2. Drive sync cron service

- Root directory: `backend`
- Start command: `bash railway/run-drive-sync-cron.sh`
- Public domain: no
- Cron schedule: set in Railway UI when you are ready

Suggested schedules:

- every 15 minutes: `*/15 * * * *`
- every 30 minutes: `*/30 * * * *`

Important:

- Railway cron jobs use UTC
- the cron service should execute the command and exit
- do not enable the in-process worker in Railway production

### 3. Daily cron service (cleaning tasks)

- Root directory: `backend`
- Start command: `bash railway/run-daily-cron.sh`
- Public domain: no
- Cron schedule: `0 2 * * *` (03:00 in Paris in winter, 04:00 in summer)

Purpose: keeps the cleaning tasks generated 14 days ahead for every active plan
(`manage.py generate_cleaning_schedules`) and processes expiry alerts (`manage.py process_alerts`). Safe to run
several times: it never duplicates tasks. Without it, tasks stop 14 days after the last plan change.
Needs the same variables as the web service (copy them with the Raw Editor), with
`DATABASE_URL=${{Postgres.DATABASE_URL}}` as a reference and `TRACCIA_IN_PROCESS=true`. In production this
service is `cookops-cron` (created 18/12/2026).

### 4. Invoice connectors cron service

Two kinds of sources (Acquisti → "Fonti automatiche delle fatture"):

- **Dedicated address (recommended)**: each customer gets `<random>@COOKOPS_INBOUND_EMAIL_DOMAIN` and forwards
  invoices there. Two ways to receive these messages (one is enough):
  - **Resend inbound (used for facture.chefside.fr)**. In Resend: add the subdomain, enable receiving, add its MX
    record in Cloudflare DNS (name `facture` only: the MX/SPF of `chefside.fr` for Google Workspace and the
    records of `mail.chefside.fr` stay untouched). Create a webhook on `email.received` pointing to
    `https://<backend>/api/v1/integration/inbound-email/resend/` and an API key. Resend has only "Full access" and
    "Sending access" keys, and reading received e-mails needs Full access: that key can also send from every
    domain of the account and manage them. Accepted for Les Tournels (12/12): key only in Railway, named
    "cookops-ricezione-fatture", replaced at the first doubt, last use checked in Resend. With more customers,
    isolate receiving in its own account/plan. Web service variables: `COOKOPS_INBOUND_EMAIL_DOMAIN=facture.chefside.fr`,
    `COOKOPS_RESEND_WEBHOOK_SECRETS` (the webhook's `whsec_…`), `COOKOPS_RESEND_API_KEY`.
    Notes: received e-mails count in the same Resend quota as sent ones (shared with mail.chefside.fr); Resend
    stores data in the United States for 30 days (to record in the GDPR register for customers).
  - **Cloudflare Email Worker** (`infra/cloudflare-email-worker`, setup in its README): needs a domain with a
    catch-all rule (apex only on Cloudflare). Variables: `COOKOPS_INBOUND_EMAIL_DOMAIN`, `COOKOPS_INBOUND_EMAIL_SECRETS`.
  The cron below reads with the AI the plain PDFs that arrived there.
- **IMAP mailbox (fallback)**: CookOps reads a mailbox with an app password (variables below).

### Team: invitations and password e-mails

- Page **Équipe** (`/team`, owners and admins): invitations for people who use a computer (single-use link,
  7 days), kitchen-only members with a 4-digit code (no e-mail, no password), password links, deactivation.
  Deactivated people keep their name on past records.
- `COOKOPS_APP_URL` (default `https://app.chefside.fr`): base of the links.
- `COOKOPS_EMAIL_FROM` (optional): sender for these e-mails, through Resend with the same `COOKOPS_RESEND_API_KEY`,
  on a domain verified for sending. Empty: no e-mail, the link is shown once to the person who invites.
  Les Tournels (25/12/2026): `CookOps <no-reply@facture.chefside.fr>`; replies reach the invoice webhook and
  are refused (sender not allowed).
  Sent e-mails use the same Resend quota as received invoices.
- First step for Les Tournels: sign in with the historic access, open Équipe, invite yourself as owner.
- Roles, enforced by the API on every change (the role is read from the membership at each request):
  - owner, admin: everything, including team, sites, organization settings and invoice connectors (admins
    cannot touch owners);
  - manager: daily work (orders, purchases, inventories, cleaning plans, HACCP), running a connector;
  - viewer, operator: read only in CookOps (operators work in Traccia).
  The integration API key and the shared historic access act as owner until the historic access is retired.
- Shared kitchen phone: a manager signed in on Traccia (own account or historic access) pairs the phone
  (`POST /api/v1/kitchen/devices/`). The phone keeps a device token (`kd_…`, only its SHA-256 is stored): it
  reads and lists the people who have a kitchen PIN. For a change, a person taps their name and types their
  PIN (`POST /api/v1/kitchen/identify`): CookOps returns a 15-minute session with the kitchen role (operator,
  never more, even for a manager), bound to that phone. 5 wrong PINs lock that person on that phone for
  15 minutes (20 per phone). Phones are removed from the Équipe page; removal and deactivation apply at once.

Cron service:

- Root directory: `backend`
- Start command: `bash railway/run-connectors-cron.sh`
- Public domain: no
- Cron schedule: `0 5-21 * * *` (every hour, 06:00–22:00 in Paris in winter)

Purpose: fetches PDF/XML attachments from the mailboxes set in Acquisti → "Fonti automatiche delle fatture"
(`manage.py run_invoice_connectors`). The mailbox is opened read only; messages stay unread. E-invoices
(Factur-X, UBL, CII) are read immediately; plain PDFs are read by the AI when the connector allows it.
Nothing is recorded as an invoice automatically: documents wait for review in Acquisti.

Each connector names the Railway variable holding its password (app password for Gmail/Outlook). The
name must start with `COOKOPS_CONNECTOR_SECRET_` (e.g. `COOKOPS_CONNECTOR_SECRET_MAIL`) and the variable must be
set on the web service and on this cron service. CookOps never stores the password itself.

## Required environment variables

Both services should share the same variables:

- `DJANGO_SECRET_KEY`
- `DJANGO_DEBUG=false`
- `DJANGO_ALLOWED_HOSTS`
- `POSTGRES_DB`
- `POSTGRES_USER`
- `POSTGRES_PASSWORD`
- `POSTGRES_HOST`
- `POSTGRES_PORT`
- `COOKOPS_API_KEYS`
- `COOKOPS_SESSION_TTL_SECONDS=28800`
- `COOKOPS_LEGACY_LOGIN_ENABLED=true`
- `COOKOPS_LEGACY_PASSWORDS`: password condivisa per le persone (web e Traccia mobile), diversa dalle `COOKOPS_API_KEYS`. Finché è vuota, le chiavi API valgono ancora come password (da eliminare).
- `COOKOPS_REGISTRATION_ENABLED=true` to expose invited workspace creation
- `COOKOPS_REGISTRATION_INVITE_CODE` with a long private pilot code
- `DEFAULT_ORGANIZATION_ID=00000000-0000-4000-8000-000000000001`
- `DEFAULT_ORGANIZATION_SLUG=chefside-france`
- `DEFAULT_ORGANIZATION_NAME=ChefSide France`
- `GOOGLE_DRIVE_FOLDER_ID`
- `GOOGLE_DRIVE_OAUTH_CLIENT_ID`
- `GOOGLE_DRIVE_OAUTH_CLIENT_SECRET`
- `GOOGLE_DRIVE_OAUTH_REFRESH_TOKEN`
- `GOOGLE_DRIVE_OAUTH_TOKEN_URI`
- `GOOGLE_DRIVE_TIMEOUT_SECONDS`

Automatic Drive import — choose **one** of the two ways, never both:

- **Worker in the web service** (Les Tournels since 12/2026): `DRIVE_IMPORT_WORKER_ENABLED=true`,
  `DRIVE_IMPORT_WORKER_DOCUMENT_TYPES=invoice` (comma list: `invoice`, `goods_receipt`, `label_capture`),
  `DRIVE_IMPORT_WORKER_SITE_IDS=<id of the site that receives the documents>` (empty = **every** active site),
  `DRIVE_IMPORT_WORKER_INTERVAL_SECONDS` (default 300), `DRIVE_IMPORT_WORKER_LIMIT` (80). The thread starts in
  each gunicorn process; a per-folder PostgreSQL advisory lock lets one import run at a time (#121) — before
  that, two processes created the same invoices twice.
- **Drive sync cron service** (section 2): `DRIVE_IMPORT_WORKER_ENABLED=false` on the web service.

In both ways a PDF already in CookOps (same content, any channel) is skipped (#119).

Optional:

- `GUNICORN_WORKERS=2`
- `GUNICORN_TIMEOUT=120`

## Activation flow

When you are ready to deploy:

1. Create the backend service from this repo with root `backend`
2. Set the start command to `bash railway/run-web.sh`
3. Add the required environment variables
4. Deploy the backend service
5. Create a second service from the same repo with root `backend`
6. Set the start command to `bash railway/run-drive-sync-cron.sh`
7. Set a cron schedule in Railway UI
8. Reuse the same database and Google Drive variables

Before the first tenancy deployment, create and verify a PostgreSQL backup. The web start command runs migrations automatically and assigns every existing site and supplier to `ChefSide France`; it does not delete or duplicate operational data.

Deploy the backend before the frontend in the same maintenance session. During the short interval, existing integrations continue to authenticate with `X-API-Key`; the new frontend exchanges the same server-side credential for a signed browser session.

## Why this layout

- the web service stays stateless
- Drive polling can stay outside the web process (cron service) — or run in it, see «Automatic Drive import»
- cron execution is controlled by Railway instead of a Python thread
