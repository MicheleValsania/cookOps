# CookOps

CookOps = **Cook Operations**: achats, stocks, BL/factures, ventes POS, rapprochements, reporting.

## Documentation
See `../docs/README.md` (index of the up-to-date documents).

## HACCP/Traccia integration (CookOps as gateway)
Transitional: the kitchen app now runs inside CookOps (`apps.traccia`, see `../docs/traccia_merge.md`); this proxy
and its variables go away when the separate Traccia service is removed (January 2027).

CookOps frontend stays single-app and calls only CookOps API.
CookOps backend proxies HACCP/Traccia calls server-to-server.

Environment variables (backend):
- `TRACCIA_API_BASE_URL` (example: `https://traccia.example.com`)
- `TRACCIA_API_KEY` (API key used by CookOps when calling Traccia)
- `TRACCIA_TIMEOUT_SECONDS` (default `12`)

Proxy endpoints exposed by CookOps:
- `GET /api/v1/haccp/traccia/ocr-queue/`
- `POST /api/v1/haccp/traccia/ocr-queue/{document_id}/validate/`
- `GET /api/v1/haccp/traccia/lifecycle/`
- `GET /api/v1/haccp/traccia/reconciliation-overview/`
- `GET/POST /api/v1/haccp/schedules/`
- `PATCH/DELETE /api/v1/haccp/schedules/{schedule_id}/`

## Import snapshots da Fiches (JSON v1.1)
- Per la lettura automatica via API configurare `FICHES_API_BASE_URL` e `FICHES_API_SERVICE_TOKEN`.
- `FICHES_API_SERVICE_TOKEN` deve coincidere con `FICHES_SERVICE_TOKEN` del backend fiches-recettes.
- Endpoint: `POST /api/v1/integration/fiches/snapshots/import-envelope/`
- Header richiesto: `X-API-Key`
- Idempotenza consigliata: `Idempotency-Key`
- Formato supportato:
  - envelope `export_version: "1.1"`
  - `source_app: "fiches-recettes"`
  - array `fiches`

Esempio PowerShell:
```powershell
Invoke-RestMethod `
  -Method POST `
  -Uri "http://127.0.0.1:8000/api/v1/integration/fiches/snapshots/import-envelope/" `
  -Headers @{ "X-API-Key" = "dev-api-key"; "Idempotency-Key" = "fiches-2026-02-28-01" } `
  -ContentType "application/json" `
  -Body (@{ envelope = (Get-Content .\fiches-techniques.json -Raw | ConvertFrom-Json) } | ConvertTo-Json -Depth 100)
```
