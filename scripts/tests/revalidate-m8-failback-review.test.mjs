import assert from "node:assert/strict";
import { generateKeyPairSync, sign } from "node:crypto";
import test from "node:test";
import { revalidateAfterWait } from "../revalidate-m8-failback-review.mjs";

const now = 1797912000000;
const challenge = "n".repeat(32);
const { publicKey, privateKey } = generateKeyPairSync("ed25519");
function fixture(offset = 10) {
  const payload = Buffer.from(JSON.stringify({
    aud: "https://accuracy-portfolio-outburst.ngrok-free.dev/mcp", challenge, client_id: "chatgpt",
    iat: now / 1000 - offset, iss: "https://accuracy-portfolio-outburst.ngrok-free.dev",
    service: "central-mcp-gateway", version: "0.55.0",
  }));
  return {
    repository: "vinicius-ssantos/personal-platform-infra", ref: "refs/heads/main",
    attempt: "1", runId: "111", operator: "operator",
    confirmation: "FAILBACK", reason: "Gateway M8 indisponivel (ensaio)",
    issuedMs: String(now - 330000), consumedMs: String(now - 300000), challenge, clock: () => now,
    attestation: payload.toString("base64url") + "." + sign(null, payload, privateKey).toString("base64url"),
    publicKeyB64: publicKey.export({ format: "der", type: "spki" }).subarray(-32).toString("base64"),
  };
}

test("one confirmed operator passes after the mandatory wait", () => {
  assert.deepEqual(revalidateAfterWait(fixture()), { ageSeconds: 10 });
});

test("refuses without the exact confirmation", () => {
  for (const confirmation of [undefined, "", "failback", "FAILBACK "]) {
    assert.throws(() => revalidateAfterWait({ ...fixture(), confirmation }), /CONFIRMATION_REQUIRED/);
  }
});

test("refuses a missing, short, long or multi-line reason", () => {
  for (const reason of [undefined, "", "curto", "x".repeat(201), "motivo valido\nFAILBACK_OPERATOR_GATE=PASS"]) {
    assert.throws(() => revalidateAfterWait({ ...fixture(), reason }), /REASON_REQUIRED/);
  }
});

test("refuses before five minutes have passed since consumption", () => {
  for (const consumedMs of [undefined, "", "bad", String(now - 299999), String(now + 1)]) {
    assert.throws(() => revalidateAfterWait({ ...fixture(), consumedMs }), /MANDATORY_WAIT_NOT_ELAPSED/);
  }
});

test("no rerun or different branch may reuse the protected job", () => {
  for (const change of [{ attempt: "2" }, { ref: "refs/heads/other" }, { repository: "other/repo" }]) {
    assert.throws(() => revalidateAfterWait({ ...fixture(), ...change }), /INVALID_REVIEW_CONTEXT/);
  }
});

test("only the time from the consumed challenge is valid after the wait", () => {
  for (const issuedMs of [undefined, "", "bad", String(now + 1), String(now - 900001)]) {
    assert.throws(() => revalidateAfterWait({ ...fixture(), issuedMs }), /CHALLENGE_EXPIRED_DURING_REVIEW/);
  }
});

test("the wait cannot revive a stale or mismatched proof", () => {
  assert.throws(() => revalidateAfterWait(fixture(901)), /ATTESTATION_STALE_OR_FUTURE/);
  assert.throws(() => revalidateAfterWait({ ...fixture(), challenge: "x".repeat(32) }), /CHALLENGE_MISMATCH/);
});
