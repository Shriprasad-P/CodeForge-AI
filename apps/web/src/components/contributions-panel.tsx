"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ApiError, createContributionRun, fetchAgentRuns, fetchContributionIssues,
  fetchContributionTargets, fetchGitHubConnections, type ContributionIssue,
} from "@/lib/api";
import { useMe } from "@/lib/auth";
import { StatusPill } from "@/components/status-pill";
import { WatchControls, UpstreamTracker, useContributionTracks } from "./contribution-monitor";
import { ContributionWorkflow } from "./contribution-workflow";

const field = "w-full rounded-md border border-border bg-background px-3 py-2.5 text-sm text-foreground";
const primary = "rounded-md bg-accent px-4 py-2.5 text-sm font-semibold text-background hover:bg-accent-soft disabled:cursor-not-allowed disabled:opacity-50";
const secondary = "rounded-md border border-border px-3 py-2 text-sm font-semibold hover:border-accent/60 disabled:opacity-50";
const checklist = [
  ["policy_reviewed", "I read the current contribution and AI-use policies and can comply."],
  ["maintainer_agreed", "The implementation direction is agreed with maintainers in the issue."],
  ["duplicates_checked", "I read the issue discussion and checked for competing work and PRs."],
  ["reproduction_verified", "I verified a real use case/reproducer (or a scoped non-bug improvement)."],
] as const;
const initialChecks = { policy_reviewed: false, maintainer_agreed: false, duplicates_checked: false, reproduction_verified: false };

function message(error: unknown) {
  return error instanceof ApiError ? error.message : "Request failed. Please try again.";
}

export function ContributionsPanel() {
  const router = useRouter();
  const me = useMe();
  const cache = useQueryClient();
  const [repository, setRepository] = useState("open-telemetry/opentelemetry-python-contrib");
  const [issue, setIssue] = useState<ContributionIssue | null>(null);
  const [manualNumber, setManualNumber] = useState("");
  const [connection, setConnection] = useState("");
  const [plan, setPlan] = useState("");
  const [checks, setChecks] = useState(initialChecks);
  const [searched, setSearched] = useState(false);
  const targets = useQuery({ queryKey: ["contributions", "targets"], queryFn: fetchContributionTargets, enabled: !!me.data, retry: false });
  const issues = useQuery({
    queryKey: ["contributions", "issues", repository],
    queryFn: () => fetchContributionIssues(repository),
    enabled: false, retry: false,
  });
  const connections = useQuery({ queryKey: ["github", "connections"], queryFn: fetchGitHubConnections, enabled: !!me.data, retry: false });
  const runs = useQuery({
    queryKey: ["agent-runs"], queryFn: fetchAgentRuns, enabled: !!me.data, retry: false,
    refetchInterval: (q) => q.state.data?.some((r) => r.contribution && ["queued", "planning", "running", "validating", "publishing"].includes(r.status)) ? 4000 : false,
  });
  const tracks = useContributionTracks(Boolean(me.data));
  const start = useMutation({
    mutationFn: createContributionRun,
    onSuccess: (run) => {
      void cache.invalidateQueries({ queryKey: ["agent-runs"] });
      router.push(`/agent?run=${encodeURIComponent(run.id)}`);
    },
  });

  useEffect(() => {
    if (me.isError && me.error instanceof ApiError && me.error.status === 401) router.replace("/login");
  }, [me.isError, me.error, router]);

  function resetPreparation() {
    setConnection(""); setPlan(""); setChecks(initialChecks); start.reset();
  }
  function changeTarget(next: string) {
    setRepository(next); setIssue(null); setManualNumber(""); setSearched(false); resetPreparation();
  }
  function choose(item: ContributionIssue) {
    setIssue(item); setManualNumber(""); resetPreparation();
  }
  const target = targets.data?.find((t) => t.repository === repository);
  const number = issue?.number ?? Number(manualNumber);
  const validNumber = Number.isInteger(number) && number > 0 && number <= 2147483647;
  const canStart = target?.agent_allowed && validNumber && connection && plan.trim().length >= 40 && Object.values(checks).every(Boolean);
  const contributionRuns = (runs.data ?? []).filter((r) => r.contribution);

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!canStart || start.isPending) return;
    start.mutate({ repository, issue_number: number, repository_connection_id: connection, plan, ...checks });
  }

  if (me.isLoading) return <p role="status" className="text-muted">Connecting to AgentDock…</p>;
  if (!me.data) return <p role="status" className="text-muted">Sign in to use the contribution workspace.</p>;

  return (
    <section className="space-y-8">
      <header>
        <h1 className="font-[family-name:var(--font-display)] text-4xl font-bold tracking-tight sm:text-5xl">Open-source contributions</h1>
        <p className="mt-3 max-w-3xl text-muted">Find real issues in Hugging Face and OpenTelemetry, prepare a focused patch in your fork, and review it in the existing coding agent. You decide what reaches upstream.</p>
      </header>
      <section className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4" aria-label="Contribution repositories">
        {targets.isError ? <p role="alert" className="text-bad">{message(targets.error)}</p> : null}
        {targets.isLoading ? <p role="status" className="text-muted">Loading repositories…</p> : null}
        {targets.data?.map((t) => (
          <button key={t.repository} type="button" aria-pressed={repository === t.repository} disabled={start.isPending}
            onClick={() => changeTarget(t.repository)}
            className={`rounded-xl border p-4 text-left transition ${repository === t.repository ? "border-accent bg-accent/10" : "border-border bg-surface/70 hover:border-accent/50"}`}>
            <p className="text-xs text-muted">{t.repository.split("/")[0]}</p>
            <h2 className="mt-2 font-semibold">{t.name}</h2>
            <p className="mt-1 text-sm text-muted">{t.focus}</p>
            <p className={`mt-3 text-xs font-medium ${t.agent_allowed ? "text-ok" : "text-warn"}`}>{t.agent_allowed ? "Reviewed agent workflow" : "Discovery only"}</p>
          </button>
        ))}
      </section>
      {target ? <div className="rounded-xl border border-border bg-surface/60 p-4 text-sm">
        <p>{target.policy}</p>
        <a className="mt-2 inline-block text-accent-soft hover:underline" target="_blank" rel="noreferrer" href={target.guide_url}>Read current contribution guidelines ↗</a>
      </div> : null}
      <div className="grid gap-6 xl:grid-cols-[1.1fr_1fr]">
        <section className="rounded-xl border border-border bg-surface/70 p-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div><h2 className="text-xl font-semibold">Issue discovery</h2><p className="mt-1 text-sm text-muted">Up to 50 recent unassigned issues, ranked by contribution-friendly labels.</p></div>
            <button type="button" className={primary} disabled={!target || issues.isFetching || start.isPending}
              onClick={() => { setSearched(true); void issues.refetch(); }}>{issues.isFetching ? "Checking GitHub…" : "Find issues"}</button>
          </div>
          <p className="mt-3 text-xs text-muted">Candidates are not reservations. GitHub availability and competing work are checked again before queuing.</p>
          {searched && issues.isError ? <p role="alert" className="mt-4 text-sm text-bad">{message(issues.error)}</p> : null}
          {searched && !issues.isFetching && !issues.isError && issues.data?.length === 0 ? <p className="mt-4 text-sm text-muted">No eligible issues in this sample.</p> : null}
          {searched && !issues.isError ? <ul className="mt-4 max-h-[40rem] space-y-2 overflow-y-auto">
            {issues.data?.map((item) => <li key={item.number} className={`rounded-lg border p-3 ${issue?.number === item.number ? "border-accent bg-accent/8" : "border-border bg-background/40"}`}>
              <div className="flex items-start justify-between gap-3">
                <a href={item.url} target="_blank" rel="noreferrer" className="min-w-0 text-sm font-medium hover:text-accent-soft hover:underline"><span className="mr-2 font-mono text-xs text-muted">#{item.number}</span>{item.title} ↗</a>
                {target?.agent_allowed ? <button type="button" className={secondary} disabled={start.isPending} onClick={() => choose(item)}>{issue?.number === item.number ? "Selected" : "Select"}</button> : null}
              </div>
              <div className="mt-2 flex flex-wrap gap-1.5">{item.labels.map((label) => <span key={label} className="rounded border border-border px-1.5 py-0.5 text-xs text-muted">{label}</span>)}</div>
              <p className="mt-2 text-xs text-muted">{item.comments} comments · label fit {item.score}/100</p>
            </li>)}
          </ul> : null}
          {target && <WatchControls key={repository} repository={repository} agentAllowed={target.agent_allowed} disabled={start.isPending} choose={choose} />}
        </section>
        <section className="rounded-xl border border-border bg-surface/70 p-5">
          <h2 className="text-xl font-semibold">Prepare a contribution</h2>
          {target?.agent_allowed && <p className="mt-2 text-xs text-muted">Parallel research and test planning → implementation → sandbox validation → independent test and code reviews → your approval.</p>}
          {!target?.agent_allowed ? <p className="mt-3 text-sm text-muted">Use discovery to find an issue and contribute manually. Coding-agent runs are not enabled for this repository.</p> :
            <form onSubmit={submit} className="mt-4 space-y-4">
              {issue ? <div className="rounded-md border border-accent/40 bg-accent/8 p-3 text-sm"><a href={issue.url} target="_blank" rel="noreferrer" className="font-semibold hover:underline">#{issue.number} {issue.title}</a><button type="button" disabled={start.isPending} className="ml-2 text-accent-soft underline" onClick={() => { setIssue(null); resetPreparation(); }}>Change</button></div> :
                <label className="block text-sm">Issue number (or select from discovery)<input className={`mt-2 ${field}`} type="number" min={1} max={2147483647} value={manualNumber} disabled={start.isPending} onChange={(e) => {setManualNumber(e.target.value); resetPreparation();}} /></label>}
              {validNumber && !issue ? <a className="text-sm text-accent-soft hover:underline" href={`https://github.com/${repository}/issues/${number}`} target="_blank" rel="noreferrer">Read issue #{number} ↗</a> : null}
              <label className="block text-sm">Your connected, synced fork
                <select className={`mt-2 ${field}`} value={connection} disabled={start.isPending} onChange={(e) => setConnection(e.target.value)}>
                  <option value="">Select a connected repository</option>
                  {connections.data?.filter((c) => c.is_active && !c.private).map((c) => <option key={c.id} value={c.id}>{c.full_name}</option>)}
                </select>
              </label>
              {connections.isError ? <p role="alert" className="text-sm text-bad">{message(connections.error)}</p> : null}
              <p className="text-xs text-muted"><a href={`https://github.com/${repository}/fork`} target="_blank" rel="noreferrer" className="text-accent-soft hover:underline">Fork on GitHub</a>, sync its default branch, then <Link href="/github" className="text-accent-soft hover:underline">connect it in AgentDock</Link>.</p>
              <label className="block text-sm">Your reproduction and implementation plan<textarea className={`mt-2 resize-y ${field}`} rows={5} maxLength={3000} value={plan} disabled={start.isPending} onChange={(e) => setPlan(e.target.value)} placeholder="What fails? How did you reproduce it? What change did maintainers agree on? Which tests should run?" /></label>
              <fieldset className="space-y-3" disabled={start.isPending}>
                <legend className="mb-2 text-sm font-medium">Before you queue</legend>
                {checklist.map(([key, label]) => <label key={key} className="flex items-start gap-2 text-sm text-muted"><input type="checkbox" checked={checks[key]} onChange={(e) => setChecks((previous) => ({ ...previous, [key]: e.target.checked }))} className="mt-1 accent-accent" />{label}</label>)}
              </fieldset>
              {start.isError ? <p className="text-sm text-bad" role="alert">{message(start.error)}</p> : null}
              <button className={primary} disabled={!canStart || start.isPending} type="submit">{start.isPending ? "Verifying upstream and fork…" : "Verify & queue agent run"}</button>
              <p className="text-xs text-muted">Runs require a real LLM, GitHub checkout mode, and an isolated network-disabled sandbox. Nothing is automatically submitted upstream.</p>
            </form>}
        </section>
      </div>
      <section className="rounded-xl border border-border bg-surface/70 p-5">
        <div className="flex flex-wrap justify-between gap-3"><div><h2 className="text-xl font-semibold">Recent contribution runs</h2><p className="mt-1 text-sm text-muted">Review the patch and validation in Coding agent. Fork PRs are not upstream merges.</p></div><button type="button" onClick={() => void runs.refetch()} className={secondary} disabled={runs.isFetching}>Refresh</button></div>
        {tracks.data && tracks.data.length > 0 && <div className="mt-4 flex flex-wrap gap-5 rounded-lg border border-border p-3 text-sm">
          <span><b className="text-ok">{tracks.data.filter((t) => t.state === "merged").length}</b> verified merged</span>
          <span><b>{tracks.data.filter((t) => t.state === "open" || t.state === "draft").length}</b> open or draft</span>
          <span><b>{tracks.data.filter((t) => t.state === "closed").length}</b> closed</span>
          <span className="text-xs text-muted">Recent tracked upstream PRs (up to 100)</span>
        </div>}
        {tracks.isError && <p role="alert" className="mt-2 text-xs text-bad">{message(tracks.error)}</p>}
        {runs.isError ? <p role="alert" className="mt-3 text-sm text-bad">{message(runs.error)}</p> : null}
        {!runs.isLoading && !runs.isError && !contributionRuns.length ? <p className="mt-4 text-sm text-muted">No contribution runs yet.</p> : null}
        <ul className="mt-4 divide-y divide-border">{contributionRuns.map((run) => {
          const info = run.contribution!;
          const fork = connections.data?.find((c) => c.id === run.repository_connection_id);
          const compareUrl = fork && run.branch_name && fork.name === info.repository.split("/")[1]
            ? `https://github.com/${info.repository}/compare/${encodeURIComponent(info.base_branch)}...${encodeURIComponent(fork.owner)}:${encodeURIComponent(run.branch_name)}?expand=1`
            : `https://github.com/${info.repository}/compare`;
          return <li className="flex flex-wrap items-center justify-between gap-3 py-3" key={run.id}>
            <div><a className="text-sm font-medium hover:underline" target="_blank" rel="noreferrer" href={`https://github.com/${info.repository}/issues/${info.issue_number}`}>{info.repository} #{info.issue_number}</a><div className="mt-1 text-xs text-muted">{new Date(run.created_at).toLocaleString()}</div></div>
            <StatusPill status={run.status} />
            <div className="flex flex-wrap gap-2">
              <Link href={`/agent?run=${encodeURIComponent(run.id)}`} className={secondary}>Review run</Link>
              {run.github_pr_url ? <a href={run.github_pr_url} target="_blank" rel="noreferrer" className={secondary}>Fork PR ↗</a> : null}
              {run.status === "succeeded" && run.branch_name && run.github_pr_url ? <a href={compareUrl} target="_blank" rel="noreferrer" className={secondary}>Compare across forks ↗</a> : null}
            </div>
            {run.contribution_workflow && <div className="w-full"><ContributionWorkflow run={run} /></div>}
            {!tracks.isError && <UpstreamTracker run={run} track={tracks.data?.find((t) => t.run_id === run.id)} />}
          </li>;
        })}</ul>
      </section>
    </section>
  );
}
