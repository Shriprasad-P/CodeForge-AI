import { describe, expect, it } from "vitest";
import { teamReviewReady } from "./contribution-workflow";
import type { AgentRun } from "@/lib/api";

describe("contribution review gate", () => {
  const roles = Object.fromEntries(["research", "test_plan", "coding", "validation", "test_review", "code_review"].map(
    (role) => [role, { status: "passed" }]));
  const run = {
    contribution: { workflow_version: 2 }, artifact_hash: "hash",
    contribution_workflow: { phase: "ready", reviewed_artifact_hash: "hash", roles },
  } as AgentRun;
  it("requires both reviewers to pass for the exact artifact", () => {
    expect(teamReviewReady(run)).toBe(true);
    expect(teamReviewReady({ ...run, artifact_hash: "other" })).toBe(false);
    expect(teamReviewReady({ ...run, contribution_workflow: null })).toBe(false);
    expect(teamReviewReady({ ...run, contribution_workflow: {
      ...run.contribution_workflow!, roles: { ...roles, code_review: { status: "blocked" } },
    } })).toBe(false);
  });
});
