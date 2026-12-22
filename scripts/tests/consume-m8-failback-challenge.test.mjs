import assert from "node:assert/strict";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";
import {
  CHALLENGE_ARTIFACT_PREFIX,
  consumeFailbackChallenge,
} from "../consume-m8-failback-challenge.mjs";

const NOW = Date.parse("2026-12-22T00:00:00Z");
const RUN_ID = "123456789";
const CURRENT_RUN_ID = "123456790";
const CHALLENGE = "0123456789abcdef0123456789abcdef";
const REPOSITORY = "vinicius-ssantos/personal-platform-infra";

function fixture({ createdAt = new Date(NOW - 60_000).toISOString(), run = {} } = {}) {
  const directory = mkdtempSync(join(tmpdir(), "m8-challenge-"));
  const challengeFile = join(directory, "challenge.txt");
  writeFileSync(challengeFile, `${CHALLENGE}\n`, { mode: 0o600 });
  let present = true;
  const requests = [];
  const fetchImpl = async (url, options = {}) => {
    requests.push({ url: String(url), method: options.method ?? "GET" });
    if (String(url).endsWith(`/actions/runs/${RUN_ID}`)) {
      return response({
        id: Number(RUN_ID),
        // REST GET /actions/runs/50935928473, independently of the verifier.
        path: ".github/workflows/m8-failback-challenge.yml",
        workflow_id: 463207836,
        repository: { full_name: REPOSITORY },
        head_repository: { full_name: REPOSITORY },
        run_attempt: 1,
        event: "workflow_dispatch",
        head_branch: "main",
        status: "completed",
        conclusion: "success",
        created_at: createdAt,
        ...run,
      });
    }
    if (String(url).includes(`/actions/runs/${RUN_ID}/artifacts?`)) {
      return response({
        artifacts: present
          ? [
              {
                id: 456,
                name: `${CHALLENGE_ARTIFACT_PREFIX}${RUN_ID}`,
                expired: false,
                workflow_run: { id: Number(RUN_ID) },
              },
            ]
          : [],
      });
    }
    if (String(url).endsWith("/actions/artifacts/456") && options.method === "DELETE") {
      present = false;
      return { ok: true, status: 204 };
    }
    throw new Error("unexpected request");
  };
  return { challengeFile, fetchImpl, requests, cleanup: () => rmSync(directory, { recursive: true }) };
}

function response(value) {
  return { ok: true, status: 200, json: async () => value };
}

function args(state, overrides = {}) {
  return {
    repository: REPOSITORY,
    challengeRunId: RUN_ID,
    currentRunId: CURRENT_RUN_ID,
    challenge: CHALLENGE,
    challengeFile: state.challengeFile,
    token: "fixture-token",
    nowMs: NOW,
    fetchImpl: state.fetchImpl,
    ...overrides,
  };
}

test("consumes the matching fresh challenge artifact after verifying its source run", async () => {
  const state = fixture();
  try {
    const result = await consumeFailbackChallenge(args(state));
    assert.deepEqual(result, { challengeRunId: RUN_ID, ageSeconds: 60 });
    assert.equal(state.requests.at(-1).method, "DELETE");
  } finally {
    state.cleanup();
  }
});

test("rejects another repository before any API request", async () => {
  const state = fixture();
  try {
    await assert.rejects(
      consumeFailbackChallenge(args(state, { repository: "other/infra" })),
      /INVALID_REPOSITORY/,
    );
    assert.equal(state.requests.length, 0);
  } finally {
    state.cleanup();
  }
});

test("rejects a replay after the artifact has been consumed", async () => {
  const state = fixture();
  try {
    await consumeFailbackChallenge(args(state));
    await assert.rejects(
      consumeFailbackChallenge(args(state)),
      /CHALLENGE_ALREADY_USED_OR_MISSING/,
    );
  } finally {
    state.cleanup();
  }
});

test("rejects a challenge that does not match the artifact and keeps it unconsumed", async () => {
  const state = fixture();
  try {
    await assert.rejects(
      consumeFailbackChallenge(args(state, { challenge: "fedcba9876543210fedcba9876543210" })),
      /CHALLENGE_MISMATCH/,
    );
    assert.equal(state.requests.length, 0);
  } finally {
    state.cleanup();
  }
});

test("rejects stale challenge runs and does not delete their artifacts", async () => {
  const state = fixture({ createdAt: new Date(NOW - 16 * 60_000).toISOString() });
  try {
    await assert.rejects(consumeFailbackChallenge(args(state)), /CHALLENGE_STALE_OR_FUTURE/);
    assert.equal(state.requests.some((request) => request.method === "DELETE"), false);
  } finally {
    state.cleanup();
  }
});

for (const [label, run] of Object.entries({
  "unrelated workflow path": { path: ".github/workflows/other.yml" },
  "workflow ref instead of REST path": { path: ".github/workflows/m8-failback-challenge.yml@refs/heads/main" },
  "different workflow at the same path": { workflow_id: 1234 },
  "different source repository": { head_repository: { full_name: "other/infra" } },
  "missing source repository": { head_repository: null },
  "different run repository": { repository: { full_name: "other/infra" } },
  "different branch": { head_branch: "other" },
  "different event": { event: "pull_request" },
  "unsuccessful run": { conclusion: "failure" },
  "unfinished run": { status: "in_progress" },
  "reissued artifact from rerun": { run_attempt: 2 },
  "different run ID": { id: 1234 },
})) {
  test(`rejects ${label} before artifact access`, async () => {
    const state = fixture({ run });
    try {
      await assert.rejects(consumeFailbackChallenge(args(state)), /UNTRUSTED_CHALLENGE_RUN/);
      assert.deepEqual(state.requests.map(({ method }) => method), ["GET"]);
    } finally {
      state.cleanup();
    }
  });
}

test("fails closed when GitHub refuses to consume the artifact", async () => {
  const state = fixture();
  const original = state.fetchImpl;
  state.fetchImpl = async (url, options) => {
    if (String(url).endsWith("/actions/artifacts/456") && options.method === "DELETE") {
      return { ok: false, status: 403 };
    }
    return original(url, options);
  };
  try {
    await assert.rejects(
      consumeFailbackChallenge(args(state)),
      /CHALLENGE_CONSUME_REJECTED/,
    );
  } finally {
    state.cleanup();
  }
});
