# Dedicated invoice addresses — Cloudflare Email Worker

Each customer gets an address such as `tournels-7f3k9qxmzb@<inbound domain>`. Their mailbox forwards a copy
of supplier invoices there (or suppliers put it in copy). Cloudflare Email Routing receives the message,
this Worker signs it and posts it to CookOps, which stores the attachments in Acquisti for review.
CookOps never holds a customer password.

```
supplier ──► facture@customer.fr ──► accounting (unchanged)
                     └─ forwarding rule ──► tournels-…@<inbound domain>
                                              Cloudflare Email Routing → this Worker (HMAC)
                                              └─► CookOps /api/v1/integration/inbound-email/
```

## Choose the inbound domain first

**Do not enable Email Routing on a domain whose mail is handled by Google Workspace or Microsoft 365**
(e.g. `chefside.fr`): Cloudflare Email Routing and Google Workspace cannot share the MX records of a
domain, and enabling it can stop the normal mailboxes of that domain.

Use a domain dedicated to receiving invoices, registered on Cloudflare (a few euros per year), for
example `chefside-factures.fr`. Its MX records belong to Email Routing only.

## Setup

1. **Secret.** Generate one value (≥ 32 characters), e.g. `python -c "import secrets; print(secrets.token_urlsafe(48))"`.
2. **CookOps (Railway, web service).**
   - `COOKOPS_INBOUND_EMAIL_DOMAIN=<inbound domain>`
   - `COOKOPS_INBOUND_EMAIL_SECRETS=<secret>`
3. **Worker.** In this folder:
   - set `COOKOPS_INBOUND_URL` in `wrangler.toml` to `https://<cookops api>/api/v1/integration/inbound-email/`;
   - optional `FALLBACK_FORWARD_TO`: a mailbox verified in Email Routing (Destination addresses) that
     receives the messages CookOps could not store;
   - `npx wrangler secret put COOKOPS_INBOUND_SECRET` (same value as step 1);
   - `npm test`, then `npx wrangler deploy`.
4. **Email Routing** on the inbound domain: enable it (Cloudflare adds the MX/SPF records), then
   Routing rules → **Catch-all** → action *Send to a Worker* → `cookops-inbound-email`.
5. **CookOps** → Acquisti → Fonti automatiche → *Aggiungi un indirizzo dedicato*. Copy the address and
   set a forwarding rule on the customer's invoice mailbox (forward *as attachment* or *redirect*, so the
   PDF stays attached). Add the supplier domains and the forwarding mailbox to *Mittenti ammessi*.
6. Send a test invoice and check Acquisti.

## Behaviour

| CookOps answer | Worker |
|---|---|
| 200 | done |
| 404 (unknown or disabled address) | rejects the e-mail ("Unknown address") |
| other error, timeout, network | forwards to `FALLBACK_FORWARD_TO`, or fails (visible in Worker logs) |
| message > 25 MiB | rejects it |

The signature is `hex(HMAC-SHA256(secret, "<timestamp>.<recipient>." + raw message))`; CookOps refuses
requests older than 5 minutes, other recipients and any modified byte.

## Rotating the secret

1. CookOps: `COOKOPS_INBOUND_EMAIL_SECRETS=<new>,<old>` and redeploy.
2. Worker: `npx wrangler secret put COOKOPS_INBOUND_SECRET` with `<new>`.
3. CookOps: `COOKOPS_INBOUND_EMAIL_SECRETS=<new>`.

## To check on the first real run

- Forwarding to `FALLBACK_FORWARD_TO` after the message body has been read: the Cloudflare docs do not
  say whether `forward()` still works after `message.raw` was consumed. Test once with CookOps stopped.
- Very large attachments on the Workers free plan can hit CPU or memory limits (Cloudflare documents
  allocation errors for big e-mails on the free tier); the paid plan removes most of them.
