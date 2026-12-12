// Run with: npm test   (Node 20+, no dependencies)
import assert from "node:assert/strict";
import { test } from "node:test";

import worker, { signMessage } from "../src/index.js";

const env = {
  COOKOPS_INBOUND_SECRET: "s".repeat(40),
  COOKOPS_INBOUND_URL: "https://cookops.test/api/v1/integration/inbound-email/",
  FALLBACK_FORWARD_TO: "riserva@chefside.test",
};

function fakeMessage(text = "Subject: Facture\r\n\r\nx") {
  const bytes = new TextEncoder().encode(text);
  return {
    to: "Tournels-ABC@facture.chefside.test",
    rawSize: bytes.byteLength,
    raw: new Response(bytes).body,
    rejected: null,
    forwardedTo: null,
    setReject(reason) {
      this.rejected = reason;
    },
    async forward(to) {
      this.forwardedTo = to;
    },
  };
}

function withFetch(handler, fn) {
  const original = globalThis.fetch;
  globalThis.fetch = handler;
  return fn().finally(() => {
    globalThis.fetch = original;
  });
}

test("posts the signed raw message and stops on 200", async () => {
  let seen;
  await withFetch(
    async (url, init) => {
      seen = { url, init };
      return new Response("{}", { status: 200 });
    },
    async () => {
      const message = fakeMessage();
      await worker.email(message, env, {});
      assert.equal(message.rejected, null);
      assert.equal(message.forwardedTo, null);
    },
  );
  const headers = seen.init.headers;
  assert.equal(seen.url, env.COOKOPS_INBOUND_URL);
  assert.equal(headers["X-CookOps-Recipient"], "tournels-abc@facture.chefside.test");
  const expected = await signMessage(env.COOKOPS_INBOUND_SECRET, headers["X-CookOps-Timestamp"], headers["X-CookOps-Recipient"], seen.init.body);
  assert.equal(headers["X-CookOps-Signature"], expected);
});

test("unknown address is rejected", async () => {
  await withFetch(async () => new Response("{}", { status: 404 }), async () => {
    const message = fakeMessage();
    await worker.email(message, env, {});
    assert.equal(message.rejected, "Unknown address");
    assert.equal(message.forwardedTo, null);
  });
});

test("server error or network failure goes to the fallback mailbox", async () => {
  await withFetch(async () => new Response("{}", { status: 500 }), async () => {
    const message = fakeMessage();
    await worker.email(message, env, {});
    assert.equal(message.forwardedTo, env.FALLBACK_FORWARD_TO);
  });
  await withFetch(async () => {
    throw new TypeError("fetch failed");
  }, async () => {
    const message = fakeMessage();
    await worker.email(message, env, {});
    assert.equal(message.forwardedTo, env.FALLBACK_FORWARD_TO);
  });
});

test("without fallback mailbox the failure is raised (visible in logs)", async () => {
  await withFetch(async () => new Response("{}", { status: 500 }), async () => {
    await assert.rejects(worker.email(fakeMessage(), { ...env, FALLBACK_FORWARD_TO: "" }, {}));
  });
});

test("oversized message is rejected without calling CookOps", async () => {
  let called = false;
  await withFetch(async () => {
    called = true;
    return new Response("{}");
  }, async () => {
    const message = fakeMessage();
    message.rawSize = 26 * 1024 * 1024;
    await worker.email(message, env, {});
    assert.equal(message.rejected, "Message too large");
  });
  assert.equal(called, false);
});
