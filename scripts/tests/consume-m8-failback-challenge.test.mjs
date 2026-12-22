import assert from "node:assert/strict";
import test from "node:test";
import {
  consumeFailbackChallenge,
  inspectFailbackChallenge,
  confirmReplayRejected,
} from "../consume-m8-failback-challenge.mjs";
import { args, fixture, NOW, response, RUN_ID } from "./m8-challenge.fixture.mjs";

test("consumes the matching fresh challenge artifact after verifying its source run", async () => {
  const state = fixture();
  try {
    const result = await consumeFailbackChallenge(args(state));
    assert.deepEqual(result, { challengeRunId: RUN_ID, createdAt: NOW - 60_000, ageSeconds: 60 });
    assert.deepEqual(state.requests.map(r => r.method), ["GET", "GET", "DELETE", "GET", "GET"]);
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

test("validates the run and artifact before download without a local file or deletion", async () => {
  const state = fixture();
  try {
    const receipt = await inspectFailbackChallenge(args(state, { challengeFile: undefined }));
    assert.equal(receipt.artifactId, 456);
    await assert.rejects(confirmReplayRejected(args(state)), /REPLAY_NOT_REJECTED/);
    assert.ok(state.requests.every(r => r.method === "GET"));
  } finally {
    state.cleanup();
  }
});

for (const [label, body, reason] of [
  ["missing list", {}, /INVALID_ARTIFACT_LIST/],
  ["incomplete response", { total_count: 1, artifacts: [] }, /INVALID_ARTIFACT_LIST/],
  ["ambiguous listing", { total_count: 2, artifacts: [{}, {}] }, /UNTRUSTED_CHALLENGE_ARTIFACT/],
  ["unexpected artifact", { total_count: 1, artifacts: [{ id: 456 }] }, /UNTRUSTED_CHALLENGE_ARTIFACT/],
]) {
  test("rejects " + label + " as evidence of replay rejection", async () => {
    const state = fixture();
    const original = state.fetchImpl;
    state.fetchImpl = (url, opts) => url.includes("/artifacts?") ? response(body) : original(url, opts);
    try {
      await assert.rejects(confirmReplayRejected(args(state)), reason);
      assert.ok(state.requests.every(r => r.method === "GET"));
    } finally {
      state.cleanup();
    }
  });
}

for (const [label, failure] of [["still visible", false], ["API failure", true]]) {
  test("a 204 alone is insufficient when the artifact readback reports " + label, async () => {
    const state = fixture();
    const original = state.fetchImpl;
    let deletes = 0;
    state.fetchImpl = async (url, options) => {
      if (options.method === "DELETE") {
        deletes++;
        return { status: 204 };
      }
      if (deletes && failure) throw new Error("transport error");
      return original(url, options);
    };
    try {
      await assert.rejects(consumeFailbackChallenge(args(state)),
        failure ? /GITHUB_API_UNAVAILABLE/ : /REPLAY_NOT_REJECTED/);
      assert.equal(deletes, 1);
    } finally {
      state.cleanup();
    }
  });
}
