import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";
import { CHALLENGE_TTL_SECONDS } from "./consume-m8-failback-challenge.mjs";
import { verifyFailbackAttestation } from "./verify-m8-failback-attestation.mjs";

const REPOSITORY = "vinicius-ssantos/personal-platform-infra";
export const WAIT_SECONDS = 5 * 60;
export const CONFIRMATION = "FAILBACK";

function fail(code) {
  throw new Error(code);
}

// Single-operator gate: explicit intent and a recorded reason replace a second reviewer.
export function assertOperatorIntent(confirmation, reason) {
  if (confirmation !== CONFIRMATION) fail("CONFIRMATION_REQUIRED");
  // One line of plain text, so it cannot forge other lines in the run summary.
  if (typeof reason !== "string" || reason.trim().length < 10 || reason.length > 200 ||
      !/^[\p{L}\p{N} .,:;_()\/#-]+$/u.test(reason)) {
    fail("REASON_REQUIRED");
  }
}

// Counted from consumption, so an old challenge cannot shorten the Environment wait timer.
export function assertMandatoryWait(consumedMs, nowMs) {
  if (typeof consumedMs !== "string" || !/^\d{13}$/.test(consumedMs) || !Number.isSafeInteger(nowMs) ||
      nowMs - Number(consumedMs) < WAIT_SECONDS * 1000) {
    fail("MANDATORY_WAIT_NOT_ELAPSED");
  }
}

export function assertChallengeFresh(issuedMs, nowMs) {
  if (typeof issuedMs !== "string" || !/^\d{13}$/.test(issuedMs) || !Number.isSafeInteger(nowMs) ||
      nowMs < Number(issuedMs) || nowMs - Number(issuedMs) > CHALLENGE_TTL_SECONDS * 1000) {
    fail("CHALLENGE_EXPIRED_DURING_REVIEW");
  }
}

export function revalidateAfterWait({
  repository, ref, attempt, runId, operator, confirmation, reason,
  issuedMs, consumedMs, challenge, attestation, publicKeyB64, clock = Date.now,
}) {
  if (repository !== REPOSITORY || ref !== "refs/heads/main" || attempt !== "1" ||
      !/^[1-9]\d{0,19}$/.test(runId ?? "") || !/^[A-Za-z0-9-]{1,39}$/.test(operator ?? "")) {
    fail("INVALID_REVIEW_CONTEXT");
  }
  assertOperatorIntent(confirmation, reason);
  const nowMs = clock();
  assertMandatoryWait(consumedMs, nowMs);
  assertChallengeFresh(issuedMs, nowMs);
  return verifyFailbackAttestation({
    attestation, challenge, publicKeyB64, nowSeconds: Math.floor(nowMs / 1000),
  });
}

async function main() {
  if (process.argv[2] === "--check-intent") {
    assertOperatorIntent(process.env.M8_FAILBACK_CONFIRMATION, process.env.M8_FAILBACK_REASON);
    process.stdout.write("FAILBACK_INTENT=CONFIRMED\n");
    return;
  }
  const key = new URL("../config/m8-legacy-failback-attestation-public-key.b64", import.meta.url);
  const options = {
    repository: process.env.GITHUB_REPOSITORY, ref: process.env.GITHUB_REF,
    attempt: process.env.GITHUB_RUN_ATTEMPT, runId: process.env.GITHUB_RUN_ID,
    operator: process.env.GITHUB_TRIGGERING_ACTOR,
    confirmation: process.env.M8_FAILBACK_CONFIRMATION, reason: process.env.M8_FAILBACK_REASON,
    issuedMs: process.env.M8_VERIFIED_CHALLENGE_ISSUED_MS,
    consumedMs: process.env.M8_CHALLENGE_CONSUMED_MS,
    challenge: process.env.M8_FAILBACK_CHALLENGE, attestation: process.env.M8_FAILBACK_ATTESTATION,
    publicKeyB64: readFileSync(key, "utf8").trim(),
  };
  const result = revalidateAfterWait(options);
  process.stdout.write(
    `FAILBACK_OPERATOR_GATE=PASS operator=${options.operator} at=${new Date().toISOString()} ` +
    `proof_age_seconds=${result.ageSeconds}\nFAILBACK_REASON=${options.reason}\n`,
  );
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
  try {
    await main();
  } catch (error) {
    const code = /^[A-Z_]+$/.test(error?.message) ? error.message : "REVALIDATION_FAILED";
    process.stderr.write(`FAILBACK_REVIEW=FAIL code=${code}\n`);
    process.exitCode = 1;
  }
}
