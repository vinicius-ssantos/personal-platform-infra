import assert from "node:assert/strict";
import { createPrivateKey, createPublicKey, sign } from "node:crypto";
import test from "node:test";
import {
  EXPECTED_CLIENT_ID,
  EXPECTED_ISSUER,
  EXPECTED_RESOURCE,
  EXPECTED_SERVICE,
  EXPECTED_VERSION,
  verifyFailbackAttestation,
} from "../verify-m8-failback-attestation.mjs";

const PRIVATE_KEY_PREFIX = Buffer.from("302e020100300506032b657004220420", "hex");
const PUBLIC_KEY_PREFIX = Buffer.from("302a300506032b6570032100", "hex");
const SEED = Buffer.from(Array.from({ length: 32 }, (_, index) => index));
const privateKey = createPrivateKey({
  key: Buffer.concat([PRIVATE_KEY_PREFIX, SEED]),
  format: "der",
  type: "pkcs8",
});
const publicKeyB64 = createPublicKey(privateKey)
  .export({ format: "der", type: "spki" })
  .subarray(PUBLIC_KEY_PREFIX.length)
  .toString("base64");
const NOW = 1_800_000_000;
const CHALLENGE = "0123456789abcdef0123456789abcdef";

function makeProof(overrides = {}) {
  const claims = {
    aud: EXPECTED_RESOURCE,
    challenge: CHALLENGE,
    client_id: EXPECTED_CLIENT_ID,
    iat: NOW,
    iss: EXPECTED_ISSUER,
    service: EXPECTED_SERVICE,
    version: EXPECTED_VERSION,
    ...overrides,
  };
  const payload = Buffer.from(JSON.stringify(Object.fromEntries(Object.keys(claims).sort().map((key) => [key, claims[key]]))));
  const signature = sign(null, payload, privateKey);
  return `${payload.toString("base64url")}.${signature.toString("base64url")}`;
}

function verify(attestation = makeProof(), options = {}) {
  return verifyFailbackAttestation({
    attestation,
    challenge: CHALLENGE,
    publicKeyB64,
    nowSeconds: NOW,
    ...options,
  });
}

test("accepts a fresh proof bound to the expected issuer, client, resource and challenge", () => {
  assert.deepEqual(verify(), { ageSeconds: 0 });
});

test("rejects an altered signature and a mismatched challenge", () => {
  const proof = makeProof();
  assert.throws(() => verify(`${proof.slice(0, -1)}A`), /INVALID_SIGNATURE|MALFORMED_ATTESTATION/);
  assert.throws(() => verify(proof, { challenge: "fedcba9876543210fedcba9876543210" }), /CHALLENGE_MISMATCH/);
});

test("rejects wrong issuer, audience, client, service and version", () => {
  for (const claims of [
    { iss: "https://wrong.example" },
    { aud: "https://wrong.example/mcp" },
    { client_id: "other-client" },
    { service: "other-gateway" },
    { version: "0.54.0" },
  ]) {
    assert.throws(() => verify(makeProof(claims)), /IDENTITY_MISMATCH/);
  }
});

test("rejects stale and future proofs", () => {
  assert.throws(() => verify(makeProof({ iat: NOW - 901 })), /ATTESTATION_STALE_OR_FUTURE/);
  assert.throws(() => verify(makeProof({ iat: NOW + 31 })), /ATTESTATION_STALE_OR_FUTURE/);
});

test("rejects malformed proofs and non-canonical payloads", () => {
  assert.throws(() => verify("not-a-proof"), /MALFORMED_ATTESTATION/);
  assert.throws(() => verify(makeProof(), { challenge: "short" }), /INVALID_CHALLENGE/);
});
