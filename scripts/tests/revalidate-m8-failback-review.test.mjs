import assert from "node:assert/strict";
import { generateKeyPairSync, sign } from "node:crypto";
import test from "node:test";
import { assertIndependentReview, revalidateAfterReview } from "../revalidate-m8-failback-review.mjs";

const now = 1797912000000;
const challenge = "n".repeat(32);
const { publicKey, privateKey } = generateKeyPairSync("ed25519");
const reviewed = {
  user: { type: "User", id: 200, login: "reviewer" }, state: "approved",
  environments: [{ id: 31533637389, name: "m8-failback" }],
};

function fixture(offset = 10) {
  const payload = Buffer.from(JSON.stringify({
    aud: "https://accuracy-portfolio-outburst.ngrok-free.dev/mcp", challenge, client_id: "chatgpt",
    iat: now / 1000 - offset, iss: "https://accuracy-portfolio-outburst.ngrok-free.dev",
    service: "central-mcp-gateway", version: "0.55.0",
  }));
  return {
    repository: "vinicius-ssantos/personal-platform-infra", ref: "refs/heads/main",
    attempt: "1", runId: "111", actorId: "100", triggeringActor: "initiator",
    issuedMs: String(now - 30000), token: "offline", challenge, clock: () => now,
    attestation: payload.toString("base64url") + "." + sign(null, payload, privateKey).toString("base64url"),
    publicKeyB64: publicKey.export({ format: "der", type: "spki" }).subarray(-32).toString("base64"),
    fetchImpl: async (url, opts) => {
      assert.equal(url, "https://api.github.com/repos/vinicius-ssantos/personal-platform-infra/actions/runs/111/approvals");
      assert.equal(opts.method ?? "GET", "GET");
      assert.equal(opts.redirect, "error");
      return { ok: true, json: async () => [reviewed] };
    },
  };
}

test("requires approval from another human for this environment on the same run", async () => {
  assert.deepEqual(await revalidateAfterReview(fixture()), { ageSeconds: 10 });
});

for (const [reason, reviews] of Object.entries({
  missing: [], bypass: [{ ...reviewed, state: "bypassed" }], rejected: [{ ...reviewed, state: "rejected" }],
  ambiguous: [reviewed, reviewed], recreated: [{ ...reviewed, environments: [{ id: 42, name: "m8-failback" }] }],
  unrelated: [{ ...reviewed, environments: [{ id: 2, name: "other" }] }],
  self: [{ ...reviewed, user: { ...reviewed.user, id: 100 } }],
  trigger: [{ ...reviewed, user: { ...reviewed.user, login: "INITIATOR" } }],
  bot: [{ ...reviewed, user: { ...reviewed.user, type: "Bot" } }],
})) {
  test("refuses review evidence: " + reason, () => {
    assert.throws(() => assertIndependentReview(reviews, "100", "initiator"), /INDEPENDENT_REVIEW_REQUIRED/);
  });
}

test("no rerun or different branch may reuse the protected job", async () => {
  for (const change of [{ attempt: "2" }, { ref: "refs/heads/other" }, { repository: "other/repo" }]) {
    await assert.rejects(revalidateAfterReview({ ...fixture(), ...change }), /INVALID_REVIEW_CONTEXT/);
  }
});

test("approval API failures do not count as approvals", async () => {
  await assert.rejects(revalidateAfterReview({ ...fixture(), fetchImpl: async () => ({ ok: false }) }),
    /GITHUB_API_REJECTED/);
});

test("only the time from the consumed challenge is valid after review", async () => {
  for (const issuedMs of [undefined, "", "bad", String(now + 1), String(now - 900001)]) {
    await assert.rejects(revalidateAfterReview({ ...fixture(), issuedMs }), /CHALLENGE_EXPIRED_DURING_REVIEW/);
  }
});

test("valid review cannot revive a stale or mismatched proof", async () => {
  await assert.rejects(revalidateAfterReview(fixture(901)), /ATTESTATION_STALE_OR_FUTURE/);
  await assert.rejects(revalidateAfterReview({ ...fixture(), challenge: "x".repeat(32) }), /CHALLENGE_MISMATCH/);
});
