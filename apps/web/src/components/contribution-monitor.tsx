"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  type AgentRun, type ContributionIssue, type ContributionTrack,
  attachContributionTrack, fetchContributionTracks, fetchContributionWatches,
  removeContributionTrack, removeContributionWatch, saveContributionWatch,
} from "@/lib/api";

const button = "rounded-md border border-border px-3 py-2 text-xs font-semibold hover:border-accent disabled:opacity-50";
const field = "rounded-md border border-border bg-background px-3 py-2 text-sm text-foreground";
const stamp = (date: string | null) => date ? new Date(date).toLocaleString() : "Not checked yet";
const errorMessage = (error: unknown) => error instanceof Error ? error.message : "Request failed.";

export function WatchControls({ repository, agentAllowed, disabled, choose }: {
  repository: string; agentAllowed: boolean; disabled: boolean; choose: (issue: ContributionIssue) => void;
}) {
  const cache = useQueryClient();
  const [interval, setIntervalHours] = useState<number | null>(null);
  const watches = useQuery({
    queryKey: ["contributions", "watches"], queryFn: fetchContributionWatches, retry: false, refetchInterval: 30000,
  });
  const watch = watches.data?.find((row) => row.repository === repository);
  const save = useMutation({
    mutationFn: saveContributionWatch,
    onSuccess: () => cache.invalidateQueries({ queryKey: ["contributions", "watches"] }),
  });
  const remove = useMutation({
    mutationFn: removeContributionWatch,
    onSuccess: () => cache.invalidateQueries({ queryKey: ["contributions", "watches"] }),
  });
  const busy = save.isPending || remove.isPending || disabled;
  return <section className="mt-5 border-t border-border pt-4">
    <h3 className="text-sm font-semibold">Scheduled discovery</h3>
    <p className="mt-1 text-xs text-muted">Opt in to read-only issue scans while the worker is running. Scans never reserve issues or start agent runs.</p>
    <div className="mt-3 flex flex-wrap items-center gap-2">
      <label className="sr-only" htmlFor="watch-interval">Scan interval</label>
      <select id="watch-interval" className={field} value={interval ?? watch?.interval_hours ?? 12}
        onChange={(e) => setIntervalHours(Number(e.target.value))} disabled={busy}>
        {[6, 12, 24].map((h) => <option key={h} value={h}>Every {h} hours</option>)}
      </select>
      <button className={button} type="button" disabled={busy || watches.isLoading || watches.isError}
        onClick={() => save.mutate({ repository, interval_hours: interval ?? watch?.interval_hours ?? 12 })}>
        {watch ? "Update schedule" : "Enable discovery schedule"}
      </button>
      {watch && <button type="button" className={button} disabled={busy} onClick={() => remove.mutate(watch.id)}>Stop schedule</button>}
    </div>
    {watches.isError && <p role="alert" className="mt-2 text-xs text-bad">{errorMessage(watches.error)}</p>}
    {(save.isError || remove.isError) && <p role="alert" className="mt-2 text-xs text-bad">{errorMessage(save.error ?? remove.error)}</p>}
    {watch && <div className="mt-3 rounded-lg border border-border bg-background/35 p-3">
      <p className="text-xs text-ok">Schedule active</p>
      <p className="mt-1 text-xs text-muted">Last verified: {stamp(watch.last_checked_at)} · Next check: {stamp(watch.next_check_at)}</p>
      {watch.last_error && <p className="mt-2 text-xs text-warn">{watch.last_error} Previous results may be stale.</p>}
      <p className="mt-3 text-xs font-medium">{watch.issues.length} saved candidates</p>
      <ul className="mt-2 max-h-48 space-y-2 overflow-y-auto">
        {watch.issues.map((issue) => <li key={issue.number} className="flex items-start justify-between gap-2 text-xs">
          <a href={issue.url} target="_blank" rel="noreferrer" className="hover:underline">#{issue.number} {issue.title}</a>
          {agentAllowed && <button type="button" disabled={disabled} className="shrink-0 text-accent-soft hover:underline" onClick={() => choose(issue)}>Use candidate</button>}
        </li>)}
      </ul>
    </div>}
  </section>;
}

export function useContributionTracks(enabled: boolean) {
  return useQuery({
    queryKey: ["contributions", "tracks"], queryFn: fetchContributionTracks, retry: false,
    enabled, refetchInterval: 30000,
  });
}

export function UpstreamTracker({ run, track }: { run: AgentRun; track?: ContributionTrack }) {
  const cache = useQueryClient();
  const [number, setNumber] = useState("");
  const attach = useMutation({ mutationFn: attachContributionTrack,
    onSuccess: () => { setNumber(""); return cache.invalidateQueries({ queryKey: ["contributions", "tracks"] }); } });
  const remove = useMutation({ mutationFn: removeContributionTrack,
    onSuccess: () => cache.invalidateQueries({ queryKey: ["contributions", "tracks"] }) });
  if (run.status !== "succeeded" || run.publication_status !== "published" || !run.github_pr_url || !run.branch_name) return null;
  const valid = Number.isInteger(Number(number)) && Number(number) > 0 && Number(number) <= 2147483647;
  return <div className="w-full rounded-lg border border-border bg-background/45 p-3">
    {track ? <div className="space-y-1 text-xs">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <a className="font-medium text-accent-soft hover:underline" href={track.url} target="_blank" rel="noreferrer">Upstream PR #{track.number} ↗</a>
        <span className={track.state === "merged" ? "text-ok" : "text-foreground"}>{track.state}</span>
        <button className={button} type="button" disabled={attach.isPending || remove.isPending} onClick={() => attach.mutate({ run_id: run.id, number: track.number })}>Refresh status</button>
        <button className={button} type="button" disabled={attach.isPending || remove.isPending} onClick={() => remove.mutate(run.id)}>Stop tracking</button>
      </div>
      <p className="text-muted">Verified {stamp(track.last_checked_at)} {track.state !== "merged" && ` · Next check: ${stamp(track.next_check_at)}`}</p>
      {run.commit_sha && track.head_sha !== run.commit_sha && <p className="text-warn">Upstream branch has changed since fork publication.</p>}
      {track.last_error && <p className="text-warn">{track.last_error} Showing last verified status.</p>}
    </div> : <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); if (valid) attach.mutate({ run_id: run.id, number: Number(number) }); }}>
      <label className="text-xs text-muted">Upstream PR number
        <input type="number" min={1} max={2147483647} className={`mt-1 block w-36 ${field}`} value={number} onChange={(e) => setNumber(e.target.value)} />
      </label>
      <button type="submit" disabled={!valid || attach.isPending} className={button}>Verify & track</button>
      <p className="w-full text-xs text-muted">Open the upstream PR yourself first. The tracker verifies your GitHub identity and published fork branch; it does not submit anything.</p>
    </form>}
    {(attach.isError || remove.isError) && <p role="alert" className="mt-2 text-xs text-bad">{errorMessage(attach.error ?? remove.error)}</p>}
  </div>;
}
