import type { AgentRun } from "@/lib/api";

const roles = [
  ["research", "Research"],
  ["test_plan", "Test planning"],
  ["coding", "Implementation"],
  ["validation", "Sandbox validation"],
  ["test_review", "Test review"],
  ["code_review", "Code review"],
] as const;

export function teamReviewReady(run: AgentRun): boolean {
  if (run.contribution?.workflow_version !== 2) return true;
  const workflow = run.contribution_workflow;
  return Boolean(run.artifact_hash && workflow?.reviewed_artifact_hash === run.artifact_hash &&
    workflow.phase === "ready" && roles.every(([key]) => workflow.roles?.[key]?.status === "passed"));
}

export function ContributionWorkflow({ run }: { run: AgentRun }) {
  if (run.contribution?.workflow_version !== 2) return null;
  const workflow = run.contribution_workflow;
  const terminal = ["failed", "cancelled", "timed_out", "step_limit_reached", "repository_revoked"].includes(run.status);
  return <div className="mt-5 border-t border-border pt-4">
    <h4 className="font-semibold">Contribution team</h4>
    <p className="mt-1 text-xs text-muted">Research and test planning run together before implementation. Independent reviews check the complete patch and recorded validation afterward.</p>
    <div className="mt-3 grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
      {roles.map(([key, label]) => {
        const result = workflow?.roles?.[key];
        const status = result?.status || "pending";
        const displayed = terminal && status === "running" ? "interrupted" : status;
        return <div key={key} className="rounded-lg border border-border bg-background/45 p-3">
          <div className="flex items-center justify-between gap-1">
            <p className="text-sm font-medium">{label}</p>
            <span className={`text-xs ${status === "passed" ? "text-ok" : status === "blocked" || displayed === "interrupted" ? "text-bad" : "text-muted"}`}>{displayed}</span>
          </div>
          {result?.summary && <p className="mt-2 whitespace-pre-wrap text-xs text-muted">{result.summary}</p>}
        </div>;
      })}
    </div>
    <p className={`mt-3 text-xs ${teamReviewReady(run) ? "text-ok" : "text-muted"}`}>
      {teamReviewReady(run) ? "Both reviews match the immutable artifact. Your approval is still required." :
        workflow?.phase === "blocked" ? "Team review blocked the contribution. Inspect the findings; publication is unavailable." :
        "Human approval unlocks only after both reviews pass for the exact validated artifact."}
    </p>
  </div>;
}
