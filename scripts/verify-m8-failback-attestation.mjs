import { readFileSync } from "node:fs";
import { createPublicKey, verify } from "node:crypto";
import { fileURLToPath, pathToFileURL } from "node:url";
import { dirname, resolve } from "node:path";

export const EXPECTED_ISSUER = "https://accuracy-portfolio-outburst.ngrok-free.dev";
export const EXPECTED_RESOURCE = `${EXPECTED_ISSUER}/mcp`;
export const EXPECTED_CLIENT_ID = "chatgpt";
export const EXPECTED_SERVICE = "central-mcp-gateway";
export const EXPECTED_VERSION = "0.55.0";
export const MAX_AGE_SECONDS = 15 * 60;
export const FUTURE_SKEW_SECONDS = 30;

const EXPECTED_KEYS = ["aud", "challenge", "client_id", "iat", "iss", "service", "version"];
const ED25519_SPKI_PREFIX = Buffer.from("302a300506032b6570032100", "hex");

function fail(code) {
  throw new Error(code);
}

function decodeBase64Url(value) {
  if (!/^[A-Za-z0-9_-]+$/.test(value)) fail("MALFORMED_ATTESTATION");
  const decoded = Buffer.from(value, "base64url");
  if (decoded.toString("base64url") !== value) fail("MALFORMED_ATTESTATION");
  return decoded;
}

// v0.55.0 is a read-only preflight. Never use its seven claims for a switch.
export function verifyFailbackAttestation(options) {
  return verifySignedProof(options, EXPECTED_KEYS, {
    issuer: EXPECTED_ISSUER, resource: EXPECTED_RESOURCE, version: EXPECTED_VERSION,
  });
}

// The caller pins this identity independently of the supplied proof.
// There is no CLI fallback to the preflight identity or the earlier schema.
const GRANT_KEYS = [...EXPECTED_KEYS, "authorized_at"].sort();
export function verifyGrantBoundAttestation(options, target) {
  let origin;
  try {
    origin = new URL(target?.issuer);
  } catch {
    fail("INVALID_TARGET");
  }
  if (origin.protocol !== "https:" || origin.origin !== target.issuer ||
      target.resource !== target.issuer + "/mcp" ||
      typeof target.version !== "string" || !/^\d+\.\d+\.\d+$/.test(target.version)) {
    fail("INVALID_TARGET");
  }
  return verifySignedProof(options, GRANT_KEYS, target);
}

function verifySignedProof({
  attestation,
  challenge,
  publicKeyB64,
  nowSeconds = Math.floor(Date.now() / 1000),
}, expectedKeys, target) {
  if (!Number.isSafeInteger(nowSeconds) || nowSeconds < 0) fail("INVALID_CLOCK");
  if (typeof challenge !== "string" || !/^[A-Za-z0-9_-]{32,128}$/.test(challenge)) {
    fail("INVALID_CHALLENGE");
  }
  if (typeof attestation !== "string" || attestation.length > 4096) {
    fail("MALFORMED_ATTESTATION");
  }
  const parts = attestation.split(".");
  if (parts.length !== 2) fail("MALFORMED_ATTESTATION");
  const payloadBytes = decodeBase64Url(parts[0]);
  const signature = decodeBase64Url(parts[1]);
  if (signature.length !== 64) fail("INVALID_SIGNATURE");

  let claims;
  let payloadText;
  try {
    payloadText = payloadBytes.toString("utf8");
    claims = JSON.parse(payloadText);
  } catch {
    fail("MALFORMED_PAYLOAD");
  }
  if (!claims || typeof claims !== "object" || Array.isArray(claims)) {
    fail("MALFORMED_PAYLOAD");
  }
  const keys = Object.keys(claims).sort();
  if (JSON.stringify(keys) !== JSON.stringify(expectedKeys)) fail("CLAIM_SET_MISMATCH");
  if (JSON.stringify(Object.fromEntries(keys.map((key) => [key, claims[key]]))) !== payloadText) {
    fail("NON_CANONICAL_PAYLOAD");
  }
  if (
    claims.iss !== target.issuer ||
    claims.aud !== target.resource ||
    claims.client_id !== EXPECTED_CLIENT_ID ||
    claims.service !== EXPECTED_SERVICE ||
    claims.version !== target.version
  ) {
    fail("IDENTITY_MISMATCH");
  }
  if (claims.challenge !== challenge) fail("CHALLENGE_MISMATCH");
  if (!Number.isSafeInteger(claims.iat)) fail("INVALID_ISSUED_AT");
  const age = nowSeconds - claims.iat;
  if (age < -FUTURE_SKEW_SECONDS || age > MAX_AGE_SECONDS) fail("ATTESTATION_STALE_OR_FUTURE");

  let publicKey;
  try {
    const rawKey = Buffer.from(publicKeyB64, "base64");
    if (rawKey.length !== 32 || rawKey.toString("base64") !== publicKeyB64) {
      fail("INVALID_PUBLIC_KEY");
    }
    publicKey = createPublicKey({
      key: Buffer.concat([ED25519_SPKI_PREFIX, rawKey]),
      format: "der",
      type: "spki",
    });
  } catch {
    fail("INVALID_PUBLIC_KEY");
  }
  if (!verify(null, payloadBytes, publicKey, signature)) fail("INVALID_SIGNATURE");
  const result = { ageSeconds: Math.max(0, age) };
  if (expectedKeys === GRANT_KEYS) {
    const authorized = claims.authorized_at;
    if (!Number.isSafeInteger(authorized) || authorized < 0 || authorized > claims.iat ||
        authorized > nowSeconds || nowSeconds - authorized > MAX_AGE_SECONDS ||
        claims.iat - authorized > MAX_AGE_SECONDS) {
      fail("INVALID_OR_STALE_GRANT");
    }
    result.grantAgeSeconds = nowSeconds - authorized;
  }
  return result;
}

function main() {
  const here = dirname(fileURLToPath(import.meta.url));
  const publicKeyPath = resolve(here, "../config/m8-legacy-failback-attestation-public-key.b64");
  const publicKeyB64 = readFileSync(publicKeyPath, "utf8").trim();
  const result = verifyFailbackAttestation({
    attestation: process.env.M8_FAILBACK_ATTESTATION,
    challenge: process.env.M8_FAILBACK_CHALLENGE,
    publicKeyB64,
  });
  process.stdout.write(`FAILBACK_ATTESTATION=PASS age_seconds=${result.ageSeconds}\n`);
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
  try {
    main();
  } catch (error) {
    const code = error instanceof Error ? error.message : "INVALID_ATTESTATION";
    process.stderr.write(`FAILBACK_ATTESTATION=FAIL code=${code}\n`);
    process.exitCode = 1;
  }
}
