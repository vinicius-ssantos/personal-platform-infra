import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";

// REST runs expose a path, not the ref-qualified github.workflow_ref.
const CHALLENGE_WORKFLOW_PATH = ".github/workflows/m8-failback-challenge.yml";
const CHALLENGE_WORKFLOW_ID = 463207836;
const CHALLENGE_REPOSITORY = "vinicius-ssantos/personal-platform-infra";
export const CHALLENGE_ARTIFACT_PREFIX = "m8-failback-challenge-";
export const CHALLENGE_TTL_SECONDS = 15 * 60;

function fail(code) {
  throw new Error(code);
}

async function githubJson(fetchImpl, url, token) {
  let response;
  try {
    response = await fetchImpl(url, {
      headers: {
        Accept: "application/vnd.github+json",
        Authorization: `Bearer ${token}`,
        "X-GitHub-Api-Version": "2022-11-28",
      },
    });
  } catch {
    fail("GITHUB_API_UNAVAILABLE");
  }
  if (!response.ok) fail("GITHUB_API_REJECTED");
  try {
    return await response.json();
  } catch {
    fail("GITHUB_API_INVALID_RESPONSE");
  }
}

export async function consumeFailbackChallenge({
  repository,
  challengeRunId,
  currentRunId,
  challenge,
  challengeFile,
  token,
  nowMs = Date.now(),
  fetchImpl = fetch,
}) {
  if (repository !== CHALLENGE_REPOSITORY) {
    fail("INVALID_REPOSITORY");
  }
  if (!/^\d{1,20}$/.test(challengeRunId ?? "") || !/^\d{1,20}$/.test(currentRunId ?? "")) {
    fail("INVALID_RUN_ID");
  }
  if (BigInt(challengeRunId) >= BigInt(currentRunId)) fail("INVALID_RUN_ORDER");
  if (typeof token !== "string" || token.length === 0) fail("MISSING_GITHUB_TOKEN");
  if (typeof challenge !== "string" || !/^[A-Za-z0-9_-]{32}$/.test(challenge)) {
    fail("INVALID_CHALLENGE");
  }

  let artifactChallenge;
  try {
    artifactChallenge = readFileSync(challengeFile, "utf8").trimEnd();
  } catch {
    fail("CHALLENGE_ARTIFACT_UNAVAILABLE");
  }
  if (artifactChallenge !== challenge) fail("CHALLENGE_MISMATCH");

  const base = `https://api.github.com/repos/${repository}`;
  const run = await githubJson(
    fetchImpl,
    `${base}/actions/runs/${challengeRunId}`,
    token,
  );
  if (
    String(run.id) !== challengeRunId ||
    run.path !== CHALLENGE_WORKFLOW_PATH ||
    run.workflow_id !== CHALLENGE_WORKFLOW_ID ||
    run.repository?.full_name !== repository ||
    run.head_repository?.full_name !== repository ||
    run.run_attempt !== 1 ||
    run.event !== "workflow_dispatch" ||
    run.head_branch !== "main" ||
    run.status !== "completed" ||
    run.conclusion !== "success"
  ) {
    fail("UNTRUSTED_CHALLENGE_RUN");
  }
  const createdAt = Date.parse(run.created_at);
  if (!Number.isFinite(createdAt)) fail("INVALID_CHALLENGE_TIME");
  const ageSeconds = (nowMs - createdAt) / 1000;
  if (ageSeconds < 0 || ageSeconds > CHALLENGE_TTL_SECONDS) {
    fail("CHALLENGE_STALE_OR_FUTURE");
  }

  const artifactName = `${CHALLENGE_ARTIFACT_PREFIX}${challengeRunId}`;
  const artifactResponse = await githubJson(
    fetchImpl,
    `${base}/actions/runs/${challengeRunId}/artifacts?per_page=100`,
    token,
  );
  const matches = (artifactResponse.artifacts ?? []).filter(
    (artifact) =>
      artifact.name === artifactName &&
      artifact.expired === false &&
      String(artifact.workflow_run?.id) === challengeRunId,
  );
  if (matches.length !== 1 || !Number.isSafeInteger(matches[0].id)) {
    fail("CHALLENGE_ALREADY_USED_OR_MISSING");
  }

  let deletion;
  try {
    deletion = await fetchImpl(
      `${base}/actions/artifacts/${matches[0].id}`,
      {
        method: "DELETE",
        headers: {
          Accept: "application/vnd.github+json",
          Authorization: `Bearer ${token}`,
          "X-GitHub-Api-Version": "2022-11-28",
        },
      },
    );
  } catch {
    fail("CHALLENGE_CONSUME_UNAVAILABLE");
  }
  if (deletion.status !== 204) fail("CHALLENGE_CONSUME_REJECTED");
  return { challengeRunId, ageSeconds: Math.max(0, Math.floor(ageSeconds)) };
}

async function main() {
  const result = await consumeFailbackChallenge({
    repository: process.env.GITHUB_REPOSITORY,
    challengeRunId: process.env.M8_FAILBACK_CHALLENGE_RUN_ID,
    currentRunId: process.env.GITHUB_RUN_ID,
    challenge: process.env.M8_FAILBACK_CHALLENGE,
    challengeFile: process.env.M8_FAILBACK_CHALLENGE_FILE,
    token: process.env.GITHUB_TOKEN,
  });
  process.stdout.write(
    `FAILBACK_CHALLENGE=CONSUMED age_seconds=${result.ageSeconds}\n`,
  );
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
  try {
    await main();
  } catch (error) {
    const code = error instanceof Error ? error.message : "CHALLENGE_REJECTED";
    process.stderr.write(`FAILBACK_CHALLENGE=FAIL code=${code}\n`);
    process.exitCode = 1;
  }
}
