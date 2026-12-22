import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";
import { CHALLENGE_TTL_SECONDS, githubJson } from "./consume-m8-failback-challenge.mjs";
import { verifyFailbackAttestation } from "./verify-m8-failback-attestation.mjs";

const REPOSITORY = "vinicius-ssantos/personal-platform-infra";
const ENVIRONMENT_ID = 31533637389;
const ENVIRONMENT_NAME = "m8-failback";

function fail(code) {
  throw new Error(code);
}

export function assertIndependentReview(reviews, actorId, triggeringActor) {
  if (!Array.isArray(reviews) || !/^[1-9]\d*$/.test(actorId ?? "") || !triggeringActor) {
    fail("MISSING_REVIEW_CONTEXT");
  }
  const relevant = reviews.filter(review => Array.isArray(review?.environments) &&
    review.environments.some(env => env?.name === ENVIRONMENT_NAME || env?.id === ENVIRONMENT_ID));
  const review = relevant[0];
  if (relevant.length !== 1 || review.state !== "approved" ||
      !review.environments.some(env => env?.name === ENVIRONMENT_NAME && env?.id === ENVIRONMENT_ID) ||
      review.user?.type !== "User" || !Number.isSafeInteger(review.user.id) || review.user.id <= 0 ||
      typeof review.user.login !== "string" || !review.user.login ||
      String(review.user.id) === actorId || review.user.login.toLowerCase() === triggeringActor.toLowerCase()) {
    fail("INDEPENDENT_REVIEW_REQUIRED");
  }
}

export function assertChallengeFresh(issuedMs, nowMs) {
  if (typeof issuedMs !== "string" || !/^\d{13}$/.test(issuedMs) || !Number.isSafeInteger(nowMs) ||
      nowMs < Number(issuedMs) || nowMs - Number(issuedMs) > CHALLENGE_TTL_SECONDS * 1000) {
    fail("CHALLENGE_EXPIRED_DURING_REVIEW");
  }
}

export async function revalidateAfterReview({
  repository, ref, attempt, runId, actorId, triggeringActor, token,
  issuedMs, challenge, attestation, publicKeyB64, clock = Date.now, fetchImpl = fetch,
}) {
  if (repository !== REPOSITORY || ref !== "refs/heads/main" || attempt !== "1" ||
      !/^[1-9]\d{0,19}$/.test(runId ?? "") || !token) {
    fail("INVALID_REVIEW_CONTEXT");
  }
  const reviews = await githubJson(fetchImpl,
    `https://api.github.com/repos/${REPOSITORY}/actions/runs/${runId}/approvals`, token);
  assertIndependentReview(reviews, actorId, triggeringActor);
  const nowMs = clock();
  assertChallengeFresh(issuedMs, nowMs);
  return verifyFailbackAttestation({
    attestation, challenge, publicKeyB64, nowSeconds: Math.floor(nowMs / 1000),
  });
}

async function main() {
  const key = new URL("../config/m8-legacy-failback-attestation-public-key.b64", import.meta.url);
  const result = await revalidateAfterReview({
    repository: process.env.GITHUB_REPOSITORY, ref: process.env.GITHUB_REF,
    attempt: process.env.GITHUB_RUN_ATTEMPT, runId: process.env.GITHUB_RUN_ID,
    actorId: process.env.GITHUB_ACTOR_ID, triggeringActor: process.env.GITHUB_TRIGGERING_ACTOR,
    token: process.env.GITHUB_TOKEN, issuedMs: process.env.M8_VERIFIED_CHALLENGE_ISSUED_MS,
    challenge: process.env.M8_FAILBACK_CHALLENGE, attestation: process.env.M8_FAILBACK_ATTESTATION,
    publicKeyB64: readFileSync(key, "utf8").trim(),
  });
  process.stdout.write(`FAILBACK_REVIEW=INDEPENDENT proof_age_seconds=${result.ageSeconds}\n`);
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
