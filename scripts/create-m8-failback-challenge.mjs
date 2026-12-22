import { randomBytes } from "node:crypto";
import { appendFileSync, writeFileSync } from "node:fs";

const runId = process.env.GITHUB_RUN_ID;
const challengeFile = process.env.M8_FAILBACK_CHALLENGE_FILE;
const summaryFile = process.env.GITHUB_STEP_SUMMARY;
if (!/^\d+$/.test(runId ?? "") || !challengeFile || !summaryFile) {
  process.stderr.write("M8_FAILBACK_CHALLENGE=FAIL code=INVALID_WORKFLOW_CONTEXT\n");
  process.exit(1);
}

const challenge = randomBytes(24).toString("base64url");
writeFileSync(challengeFile, `${challenge}\n`, { flag: "wx", mode: 0o600 });
appendFileSync(
  summaryFile,
  `## M8 failback challenge\n\nRun ID: \`${runId}\`\n\nChallenge: \`${challenge}\`\n\n` +
    "Use this challenge with `gateway.confirm_failback_readiness`; it expires after 15 minutes.\n",
  { mode: 0o600 },
);
process.stdout.write("M8_FAILBACK_CHALLENGE=CREATED\n");
