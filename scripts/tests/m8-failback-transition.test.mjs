import assert from "node:assert/strict";
import { generateKeyPairSync, sign } from "node:crypto";
import { once } from "node:events";
import { createServer } from "node:http";
import test from "node:test";
import { consumeFailbackChallenge } from "../consume-m8-failback-challenge.mjs";
import { assertChallengeFresh, assertIndependentReview } from "../revalidate-m8-failback-review.mjs";
import { verifyFailbackAttestation, verifyGrantBoundAttestation } from "../verify-m8-failback-attestation.mjs";
import { args, CHALLENGE, fixture, NOW } from "./m8-challenge.fixture.mjs";

// Frozen test identities. No live connector, provider, credential or external URL is accepted.
const target = Object.freeze({
  issuer: "https://legacy.example.test",
  resource: "https://legacy.example.test/mcp",
  version: "0.55.0", // unreleased Gateway contract tested at source, not the published binary
});
const reviewer = {
  user: { type: "User", id: 200, login: "reviewer" }, state: "approved",
  environments: [{ id: 31533637389, name: "m8-failback" }],
};
const { privateKey, publicKey } = generateKeyPairSync("ed25519");
const publicKeyB64 = publicKey.export({ format: "der", type: "spki" }).subarray(-32).toString("base64");
const now = NOW / 1000;

function proof(changes = {}) {
  const payload = Buffer.from(JSON.stringify({
    aud: target.resource, authorized_at: now - 20, challenge: CHALLENGE, client_id: "chatgpt",
    iat: now - 1, iss: target.issuer, service: "central-mcp-gateway", version: target.version,
    ...changes,
  }));
  return {
    attestation: payload.toString("base64url") + "." + sign(null, payload, privateKey).toString("base64url"),
    challenge: CHALLENGE, publicKeyB64, nowSeconds: now,
  };
}

test("old and new proof shapes remain mutually exclusive", () => {
  assert.throws(() => verifyFailbackAttestation(proof()), /CLAIM_SET_MISMATCH/);
  assert.throws(() => verifyGrantBoundAttestation(proof({ authorized_at: undefined }), target),
    /CLAIM_SET_MISMATCH/);
  assert.deepEqual(verifyGrantBoundAttestation(proof({ authorized_at: now - 900 }), target),
    { ageSeconds: 1, grantAgeSeconds: 900 });
});

test("rejects invalid clocks, grant times and unpinned targets", () => {
  for (const authorized_at of [null, "0", now, now - 1.5, now - 901, now + 1]) {
    assert.throws(() => verifyGrantBoundAttestation(proof({ authorized_at }), target),
      /INVALID_OR_STALE_GRANT/);
  }
  for (const bad of [null, {}, { ...target, issuer: "http://legacy.example.test" },
    { ...target, resource: "https://m8.example.test/mcp" }, { ...target, version: "" }]) {
    assert.throws(() => verifyGrantBoundAttestation(proof(), bad), /INVALID_TARGET/);
  }
  assert.throws(() => verifyGrantBoundAttestation({ ...proof(), nowSeconds: NaN }, target),
    /INVALID_CLOCK/);
});

async function listen(t, handler) {
  const server = createServer(handler);
  server.listen(0, "127.0.0.1");
  await once(server, "listening");
  t.after(() => new Promise(resolve => {
    server.close(resolve);
    server.closeAllConnections();
  }));
  const origin = "http://127.0.0.1:" + server.address().port;
  return (path, options = {}) => fetch(origin + path, {
    ...options, signal: AbortSignal.timeout(3000), redirect: "error",
  });
}

// Real HTTP forwarding to two local servers. The client identity header is a fixture,
// not an OAuth implementation. Only this test provider promises atomic If-Match.
async function lab(t, faults = {}) {
  const state = fixture();
  t.after(state.cleanup);
  const events = [];
  const backends = {};
  for (const name of ["m8", "legacy"]) {
    backends[name] = await listen(t, (req, res) => {
      if (req.headers["x-test-client"] !== name || faults.deny === name) {
        res.writeHead(401).end();
        return;
      }
      res.end(JSON.stringify({ name, ready: faults.down !== name, read: faults.unreadable !== name }));
    });
  }
  let route = { name: "m8", version: 14 };
  const admin = () => {
    route = { name: "m8", version: route.version + 1 };
    events.push("external:" + route.version);
  };
  const request = await listen(t, async (req, res) => {
    if (req.method === "GET" && req.url === "/route") {
      res.end(JSON.stringify(route));
      return;
    }
    if (req.method === "PUT" && ["/route/m8", "/route/legacy"].includes(req.url)) {
      const name = req.url.slice("/route/".length);
      if (faults.race === name) admin();
      if (req.headers["if-match"] !== '"' + route.version + '"') {
        res.writeHead(412).end();
        return;
      }
      route = { name, version: route.version + 1 };
      events.push("write:" + name + ":" + route.version);
      res.end(JSON.stringify(route));
      return;
    }
    if (req.method !== "GET" || req.url !== "/mcp") return res.writeHead(404).end();
    try {
      const reply = await backends[route.name]("/mcp", {
        headers: { "x-test-client": req.headers["x-test-client"] },
      });
      res.writeHead(reply.status).end(await reply.text());
    } catch {
      res.writeHead(502).end();
    }
  });

  async function readback(expected) {
    const actual = await (await request("/route")).json();
    assert.deepEqual(actual, expected, "ROUTE_DRIFT");
    const reply = await request("/mcp", { headers: { "x-test-client": expected.name } });
    if (reply.status !== 200) throw Error("CLIENT_DENIED");
    const data = await reply.json();
    if (data.name !== expected.name || data.ready !== true || data.read !== true) {
      throw Error("READBACK_FAILED");
    }
    events.push("read:" + data.name + ":" + actual.version);
  }

  async function swap(from, name) {
    const reply = await request("/route/" + name, {
      method: "PUT", headers: { "If-Match": '"' + from.version + '"' },
    });
    if (reply.status === 412) throw Error("ROUTE_CONFLICT");
    assert.equal(reply.status, 200);
    const applied = await reply.json();
    assert.deepEqual(applied, { name, version: from.version + 1 });
    return applied;
  }

  async function exercise({ signed = proof(), reviews = [reviewer], delay = 0 } = {}) {
    verifyGrantBoundAttestation(signed, target);
    const receipt = await consumeFailbackChallenge(args(state));
    assertIndependentReview(reviews, "100", "operator");
    const initial = { name: "m8", version: 14 };
    await readback(initial);
    const actionTime = NOW + delay;
    assertChallengeFresh(String(receipt.createdAt), actionTime);
    verifyGrantBoundAttestation({ ...signed, nowSeconds: Math.floor(actionTime / 1000) }, target);
    const applied = await swap(initial, "legacy");
    try {
      await readback(applied);
    } finally {
      // Restore only the version returned by our own switch, even on failed health/auth.
      const restored = await swap(applied, initial.name);
      await readback(restored);
    }
  }
  return { exercise, events, state, current: () => route };
}

test("consumes once, switches, reads both backends and restores before rejecting replay", async t => {
  const { exercise, events, state } = await lab(t);
  await exercise();
  await assert.rejects(exercise(), /CHALLENGE_ALREADY_USED_OR_MISSING/);
  assert.equal(state.requests.filter(r => r.method === "DELETE").length, 1);
  assert.deepEqual(events, [
    "read:m8:14", "write:legacy:15", "read:legacy:15", "write:m8:16", "read:m8:16",
  ]);
});

for (const [label, change, reason] of [
  ["legacy claim set", { authorized_at: undefined }, /CLAIM_SET_MISMATCH/],
  ["expired grant with fresh signature", { authorized_at: now - 901 }, /INVALID_OR_STALE_GRANT/],
  ["different issuer", { iss: "https://m8.example.test" }, /IDENTITY_MISMATCH/],
  ["different public host", { aud: "https://m8.example.test/mcp" }, /IDENTITY_MISMATCH/],
  ["wrong client", { client_id: "other" }, /IDENTITY_MISMATCH/],
  ["unreviewed version", { version: "0.54.0" }, /IDENTITY_MISMATCH/],
  ["unrelated challenge", { challenge: "a".repeat(32) }, /CHALLENGE_MISMATCH/],
]) {
  test("no consumption or write for " + label, async t => {
    const { exercise, state, events } = await lab(t);
    await assert.rejects(exercise({ signed: proof(change) }), reason);
    assert.deepEqual(state.requests, []);
    assert.deepEqual(events, []);
  });
}

for (const [label, options, reason] of [
  ["no signature", { signed: { ...proof(), attestation: undefined } }, /MALFORMED_ATTESTATION/],
  ["no reviewer", { reviews: [] }, /INDEPENDENT_REVIEW_REQUIRED/],
  ["self approval", { reviews: [{ ...reviewer, user: { ...reviewer.user, id: 100 } }] },
    /INDEPENDENT_REVIEW_REQUIRED/],
  ["expired challenge", { delay: 840001 }, /CHALLENGE_EXPIRED_DURING_REVIEW/],
  ["grant aged during review", { delay: 2000, signed: proof({ authorized_at: now - 899 }) },
    /INVALID_OR_STALE_GRANT/],
]) {
  test("no route write after " + label, async t => {
    const { exercise, events, current } = await lab(t);
    await assert.rejects(exercise(options), reason);
    assert.equal(events.some(event => event.startsWith("write:")), false);
    assert.deepEqual(current(), { name: "m8", version: 14 });
  });
}

for (const fault of ["down", "deny", "unreadable"]) {
  test("restores and checks M8 after legacy readback fails: " + fault, async t => {
    const { exercise, events } = await lab(t, { [fault]: "legacy" });
    await assert.rejects(exercise(), fault === "deny" ? /CLIENT_DENIED/ : /READBACK_FAILED/);
    assert.deepEqual(events, ["read:m8:14", "write:legacy:15", "write:m8:16", "read:m8:16"]);
  });
}

test("out-of-band action before switch invalidates even a same-destination snapshot", async t => {
  const { exercise, events } = await lab(t, { race: "legacy" });
  await assert.rejects(exercise(), /ROUTE_CONFLICT/);
  assert.deepEqual(events, ["read:m8:14", "external:15"]);
});

test("out-of-band recovery during rollback stops blind restoration", async t => {
  const { exercise, events, current } = await lab(t, { race: "m8" });
  await assert.rejects(exercise(), /ROUTE_CONFLICT/);
  assert.deepEqual(events, ["read:m8:14", "write:legacy:15", "read:legacy:15", "external:16"]);
  assert.deepEqual(current(), { name: "m8", version: 16 });
});
