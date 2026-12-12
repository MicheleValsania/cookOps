// Cloudflare Email Worker for the dedicated invoice addresses (<random>@facture.chefside.fr).
//
// Every message received by Email Routing on the subdomain is signed and posted to CookOps:
//   POST {COOKOPS_INBOUND_URL}   body = raw RFC 822 message
//   X-CookOps-Timestamp: unix seconds
//   X-CookOps-Recipient: envelope recipient (lower case)
//   X-CookOps-Signature: hex HMAC-SHA256(secret, "<timestamp>.<recipient>." + raw message)
// CookOps answers 200 (stored), 404 (unknown address: the e-mail is rejected) or an error (the e-mail
// goes to FALLBACK_FORWARD_TO, if set, so that nothing is lost).
//
// Secrets and variables (wrangler secret put / wrangler.toml [vars]):
//   COOKOPS_INBOUND_SECRET  same value as one of COOKOPS_INBOUND_EMAIL_SECRETS on CookOps (>= 32 chars)
//   COOKOPS_INBOUND_URL     https://<cookops-api>/api/v1/integration/inbound-email/
//   FALLBACK_FORWARD_TO     optional, a verified Email Routing destination address

const MAX_BYTES = 25 * 1024 * 1024;

const encoder = new TextEncoder();

function toHex(buffer) {
  return [...new Uint8Array(buffer)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

export async function signMessage(secret, timestamp, recipient, raw) {
  const key = await crypto.subtle.importKey(
    "raw",
    encoder.encode(secret),
    { name: "HMAC", hash: "SHA-256" },
    false,
    ["sign"],
  );
  const prefix = encoder.encode(`${timestamp}.${recipient.trim().toLowerCase()}.`);
  const data = new Uint8Array(prefix.byteLength + raw.byteLength);
  data.set(prefix, 0);
  data.set(raw, prefix.byteLength);
  return toHex(await crypto.subtle.sign("HMAC", key, data));
}

async function fallback(message, env, reason) {
  if (env.FALLBACK_FORWARD_TO) {
    await message.forward(env.FALLBACK_FORWARD_TO);
    return;
  }
  // No fallback mailbox: fail, so that the problem is visible in the Worker logs.
  throw new Error(`CookOps did not store the message: ${reason}`);
}

export default {
  async email(message, env, ctx) {
    if (message.rawSize > MAX_BYTES) {
      message.setReject("Message too large");
      return;
    }
    if (!env.COOKOPS_INBOUND_SECRET || !env.COOKOPS_INBOUND_URL) {
      await fallback(message, env, "worker not configured");
      return;
    }
    // message.raw can be read only once.
    const raw = new Uint8Array(await new Response(message.raw).arrayBuffer());
    const recipient = String(message.to || "").trim().toLowerCase();
    const timestamp = String(Math.floor(Date.now() / 1000));
    const signature = await signMessage(env.COOKOPS_INBOUND_SECRET, timestamp, recipient, raw);

    let response = null;
    try {
      response = await fetch(env.COOKOPS_INBOUND_URL, {
        method: "POST",
        headers: {
          "Content-Type": "message/rfc822",
          "X-CookOps-Timestamp": timestamp,
          "X-CookOps-Recipient": recipient,
          "X-CookOps-Signature": signature,
        },
        body: raw,
      });
    } catch (error) {
      await fallback(message, env, `network: ${error}`);
      return;
    }
    if (response.ok) return;
    if (response.status === 404) {
      message.setReject("Unknown address");
      return;
    }
    await fallback(message, env, `HTTP ${response.status}`);
  },
};
