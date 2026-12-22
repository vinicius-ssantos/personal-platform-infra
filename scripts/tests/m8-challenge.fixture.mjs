import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { CHALLENGE_ARTIFACT_PREFIX } from "../consume-m8-failback-challenge.mjs";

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
        total_count: present ? 1 : 0,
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

export { args, CHALLENGE, fixture, NOW, response, RUN_ID };
