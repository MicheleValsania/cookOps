# CookOps

Operations app of the ChefSide ecosystem for professional kitchens: purchases (delivery notes, invoices,
automatic invoice sources), stock and inventories, purchase orders ("Comande") computed from Fiches recipes,
reconciliations, HACCP and traceability (with the Traccia mobile app), POS reports.

Part of ChefSide with **Fiches-recettes** (recipes, food cost; CookOps reads it only through its API) and
**Traccia** (mobile app for the kitchen team; CookOps is its backend gateway).

## Layout

| Folder | What |
|---|---|
| `backend/` | Django + Django REST Framework API (Python 3.12, PostgreSQL). Apps: `core` (organizations, sites, auth, Comande), `catalog` (suppliers, supplier products), `purchasing` (delivery notes, invoices, purchase orders, reconciliation), `inventory` (stock, inventories), `integration` (documents, AI/e-invoice reading, invoice sources, Fiches, HACCP/Traccia), `pos` |
| `frontend/` | React 18 + TypeScript + Vite single-page app (`app.chefside.fr`). Texts in `src/i18n.ts` (it, fr, en) |
| `infra/cloudflare-email-worker/` | Optional Cloudflare Email Worker for the dedicated invoice addresses (Resend inbound is the one used today) |
| `docs/` | Architecture and operations, see below |

## Run locally

```bash
# backend
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # then fill what you need; DJANGO_DEBUG=true for local work
python manage.py migrate
python manage.py runserver    # http://127.0.0.1:8000/api/v1/

# frontend (another terminal)
cd frontend
npm install
npm run dev                   # http://127.0.0.1:5173, talks to VITE_API_BASE_URL (default the local backend)
```

## Checks before a pull request

```bash
cd backend && ruff check . && python manage.py check && python manage.py test
cd frontend && npm run build
```

CI runs the same on every pull request (tests on PostgreSQL), plus the Worker's tests.
Pull requests target `main` directly; no chains of pull requests on intermediate branches.

## Deploy

- Backend on Railway: start command `bash railway/run-web.sh` (applies migrations, then starts gunicorn);
  cron services and every environment variable in `docs/railway_deploy.md` and `backend/.env.example`.
  Missing or inconsistent variables are reported at start-up as `cookops.W0xx` warnings in the deploy logs.
- Frontend: static build of `frontend/` on Cloudflare Pages (app.chefside.fr).

## Documentation

Index of what is up to date: `docs/README.md`. The main ones:

- `docs/strategy/chefside-orientamento-strategico.md` — strategic orientation of the Chefside ecosystem (Italian, working document).
- `docs/architecture.md` — principles, data ownership between CookOps, Fiches and Traccia, main flows.
- `docs/railway_deploy.md` — services, variables, invoice reception (Resend / Cloudflare), team e-mails, crons.
- `docs/backup_restore.md` — nightly database backup and restore.
- `docs/traccia_merge.md` — kitchen app (former Traccia backend) inside CookOps, and the switch procedure.
- `docs/tenancy_security.md` — multi-organization status and the checklist before a second customer.
- `docs/glossary.md` — interface vocabulary (fr / it / en).

`docs/archive/` holds older documents (former Traccia contract, MVP data model, OpenAPI skeleton…), kept for history only.
- `backend/README.md` — backend notes (Traccia proxy, Fiches snapshots).
