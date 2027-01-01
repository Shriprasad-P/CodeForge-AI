import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ContributionsPanel } from "./contributions-panel";

const push = vi.fn();
const replace = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push, replace }) }));

const repository = "open-telemetry/opentelemetry-python-contrib";
const githubUrl = "https://github.com/" + repository;
const targets = [
  { repository, name: "OpenTelemetry Python Contrib", focus: "Instrumentation", agent_allowed: true, policy: "Read policy", guide_url: githubUrl + "/blob/main/CONTRIBUTING.md" },
  { repository: "huggingface/transformers", name: "Transformers", focus: "Models", agent_allowed: false, policy: "Discovery only", guide_url: "https://github.com/huggingface/transformers/blob/main/CONTRIBUTING.md" },
];
const issue = { repository, number: 42, title: "Correct tracing", url: githubUrl + "/issues/42", labels: ["bug"], score: 15, comments: 2, updated_at: "2026-01-01" };

function setup() {
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    if (url.endsWith("/api/auth/me")) return Response.json({ id: "me", email: "me@example.org", display_name: "Me" });
    if (url.endsWith("/api/contributions/targets")) return Response.json(targets);
    if (url.includes("/api/contributions/issues?")) return Response.json([issue]);
    if (url.endsWith("/api/github/connections")) return Response.json([{ id: "fork", full_name: "me/fork", private: false, is_active: true }]);
    if (url.endsWith("/api/agent-runs")) return Response.json([]);
    if (url.endsWith("/api/contributions/watches") || url.endsWith("/api/contributions/tracks")) return Response.json([]);
    if (url.endsWith("/api/contributions/runs") && init?.method === "POST") return Response.json({ id: "new-run" });
    return new Response("not found", { status: 404 });
  });
  vi.stubGlobal("fetch", fetchMock);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><ContributionsPanel /></QueryClientProvider>);
  return fetchMock;
}

afterEach(() => { cleanup(); vi.unstubAllGlobals(); push.mockReset(); replace.mockReset(); });

describe("ContributionsPanel", () => {
  it("discovers only on request and requires all review gates before queue", async () => {
    const fetchMock = setup();
    const user = userEvent.setup();
    const find = await screen.findByRole("button", { name: "Find issues" });
    await waitFor(() => expect(find).toBeEnabled());
    expect(fetchMock.mock.calls.some(([url]) => String(url).includes("/api/contributions/issues?"))).toBe(false);
    await user.click(find);
    await user.click(await screen.findByRole("button", { name: "Select" }));
    await user.selectOptions(screen.getByLabelText("Your connected, synced fork"), "fork");
    await user.type(screen.getByLabelText("Your reproduction and implementation plan"), "Reproduced the failure locally and agreed on adding a regression test with maintainers.");
    const submit = screen.getByRole("button", { name: "Verify & queue agent run" });
    expect(submit).toBeDisabled();
    for (const check of screen.getAllByRole("checkbox")) await user.click(check);
    expect(submit).toBeEnabled();
    await user.click(submit);
    await waitFor(() => expect(push).toHaveBeenCalledWith("/agent?run=new-run"));
    const request = fetchMock.mock.calls.find(([url]) => String(url).endsWith("/api/contributions/runs"));
    expect(JSON.parse(String(request?.[1]?.body))).toMatchObject({
      repository, issue_number: 42, repository_connection_id: "fork", policy_reviewed: true,
      maintainer_agreed: true, duplicates_checked: true, reproduction_verified: true,
    });
  });

  it("enables a schedule without queueing a contribution", async () => {
    const fetchMock = setup();
    const user = userEvent.setup();
    const enable = await screen.findByRole("button", { name: "Enable discovery schedule" });
    await waitFor(() => expect(enable).toBeEnabled());
    await user.selectOptions(screen.getByLabelText("Scan interval"), "6");
    await user.click(enable);
    await waitFor(() => expect(fetchMock.mock.calls.some(([url, init]) =>
      String(url).endsWith("/api/contributions/watches") && init?.method === "PUT"
    )).toBe(true));
    const request = fetchMock.mock.calls.find(([url, init]) =>
      String(url).endsWith("/api/contributions/watches") && init?.method === "PUT");
    expect(JSON.parse(String(request?.[1]?.body))).toEqual({ repository, interval_hours: 6 });
    expect(fetchMock.mock.calls.some(([url]) => String(url).endsWith("/api/contributions/runs"))).toBe(false);
  });

  it("does not offer agent writes for Transformers", async () => {
    setup();
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: /Transformers/ }));
    expect(screen.queryByRole("button", { name: "Verify & queue agent run" })).not.toBeInTheDocument();
    expect(screen.getByText(/Coding-agent runs are not enabled/)).toBeInTheDocument();
  });
});
