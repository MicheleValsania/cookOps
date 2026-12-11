# Contracts and Compatibility (CookOps v0.1)

## 1) Fiches <-> CookOps

Two catalogs, two purposes: Fiches owns the recipe catalog (products used in fiches, operational price for the
theoretical food cost); CookOps owns the purchase catalog (products as invoiced, codes, real prices). Neither app
creates or edits the other's products.

CookOps writes only, with the Fiches service token:
- missing supplier codes on linked Fiches products: `POST /api/integration/supplier-product-codes`;
- real purchase prices from validated invoices: `POST /api/integration/supplier-prices` (stable `ref` per line).

Rules:

- a CookOps product is linked once to a Fiches product (suggested by name, confirmed by a person); prices are
  then matched by supplier code or `fiches_product_id`, never by name alone
- Fiches ids are stable: never recycle a product id; rename = same id, new `name`
- after a merge of duplicate products in Fiches, the links to the removed product must be redone in CookOps
- full contract on the Fiches side: `docs/COOKOPS_INTEGRATION_CONTRACT.md` in `fiches-recettes`
- Fiches export to CookOps uses JSON envelope `export_version: "1.1"` with `source_app: "fiches-recettes"`
- snapshot import endpoint in CookOps:
  - `POST /api/v1/integration/fiches/snapshots/import-envelope/`
  - hash rule: SHA-256 on canonical payload
  - unchanged hash => ignore snapshot
  - changed hash => create a new snapshot and keep history

## 2) Traccia <-> CookOps

Shared payloads must use a versioned contract (`schema_version`) and canonical quantities.

Rules:

- accept unknown optional fields for forward compatibility and log them
- reject invalid payloads when contract-critical fields are broken
- use CookOps as planning/admin source of truth
- use Traccia as execution/traceability source of truth

For the current HACCP alignment, see:

- [haccp_alignment.md](/c:/Users/user/chefside/cookOps/docs/haccp_alignment.md)
- [traccia_api_haccp_v1.md](/c:/Users/user/chefside/cookOps/docs/traccia_api_haccp_v1.md)

Key direction:

- sites are created and governed from CookOps web
- sectors and cold points must be modeled explicitly in Traccia
- temperature and label planning should be authored in CookOps, executed in Traccia
- Traccia planning UI should become hidden or read-only once CookOps planning is complete

## 3) Versioning

- minor/patch = add optional fields
- major = breaking change + new integration pipeline

## 4) Golden Payload Tests

Maintain at least:

- `valid.json`
- `warning.json`
- `invalid.json`
