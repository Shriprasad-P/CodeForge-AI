# Open-source contribution workspace

The `/contributions` route is an opt-in extension of AgentDock's existing durable agent and review pipeline, not a separate execution system. It never opens upstream issues, comments or pull requests.

## Targets and policy

| Repository | Mode |
| --- | --- |
| [Hugging Face Transformers](https://github.com/huggingface/transformers/blob/main/CONTRIBUTING.md) | Discovery only; first-time contributors must not submit agent-written code or descriptions. |
| [Hugging Face Datasets](https://github.com/huggingface/datasets/blob/main/CONTRIBUTING.md) | Human-scoped, real-use-case/reproducer changes discussed with maintainers. |
| [OpenTelemetry Python](https://github.com/open-telemetry/opentelemetry-python/blob/main/AGENTS.md) | Human-reviewed assistance after maintainer agreement. |
| [OpenTelemetry Python Contrib](https://github.com/open-telemetry/opentelemetry-python-contrib/blob/main/CONTRIBUTING.md) | Human-reviewed assistance, narrowly scoped changes, tests and lint. |

Read the latest upstream rules and the [OpenTelemetry community GenAI policy](https://github.com/open-telemetry/community/blob/main/policies/genai.md) before every contribution. Do not submit AI-written comments or speculative bug fixes. If a policy changes or prohibits your intended contribution, do not queue it.

## Setup

1. Migrate the control-plane database with `alembic upgrade head` from `apps/api` (migrations 0011–0012 add contribution context, specialist state, and monitoring tables).
2. Configure the existing [GitHub App](github-app.md) and a real supported LLM (`openai` or `ollama`); the fake/demo provider is not accepted for contribution runs.
3. Set `SANDBOX_CHECKOUT_MODE=github` and keep `SANDBOX_NETWORK_DISABLED=true`. Configure identical settings for API and worker.
4. Fork an allowed upstream repository into your linked personal GitHub account, sync its default branch, grant the app access to the fork, and connect it from Repositories.
5. Open **Contributions**. Choose a repository and click **Find issues**. The sample is limited to 50 recent, unassigned, open issues; pull requests and locked issues are excluded. The score is a deterministic label heuristic, not maintainer approval, issue difficulty, or a prediction of merge probability.
6. Read the issue and linked discussions. Confirm a concrete use case and the implementation direction with maintainers yourself; check for competing pull requests. Choose an issue or enter its number. Supply your own reproduction evidence and focused plan, choose the fork, and confirm all four checklist items.
7. **Verify & queue agent run** rechecks issue status, assignees, a bounded timeline and a competing-PR search; verifies the connected fork's identity and parent; verifies its default-branch SHA equals upstream; and saves the verified context alongside the existing agent run and durable outbox event. The checkout worker rejects a moved base before entering its sandbox. These checks are conservative heuristics, not a guarantee that another contributor is not working on an issue.
8. In **Coding agent**, inspect the specialist findings, actual validation output and the diff. New runs must pass the hash-bound review gate described below. A truncated contribution diff cannot be approved. Approve only a focused, understandable, tested change. Existing immutable-artifact publication opens a PR **in your own fork**.
9. If the fork review is satisfactory, recheck upstream policy, issue status and branch divergence. Use the upstream Compare page (select compare across forks and the published branch), and write any upstream PR description and discussion replies yourself. You are responsible for disclosure, scope, testing and responding to maintainers. No upstream PR is opened automatically.

## Specialist workflow (new runs)

1. Research and test-planning specialists receive a small, explicitly partial repository layout and excerpts from CONTRIBUTING.md/AGENTS.md. They give scoped recommendations without tools or edits.
2. The existing coding agent edits within the isolated sandbox and must verify those recommendations itself.
3. The existing sandbox executes the chosen validation command against the final changes.
4. Separate test-review and code-review model requests inspect the full immutable text patch and recorded validation evidence. Invalid model responses, missing evidence, a binary/oversized/truncated patch, or a blocked review prevent publication.
5. All six stages must have passed and the reviewed artifact hash must exactly match the artifact selected for human approval. The API and publication worker enforce this. Older v1 runs keep their original approval rules.

The specialists share the configured model; they are not independent security auditors. Only the coding agent has tools. The workflow uses the existing run deadline and context budget, with at most two simultaneous specialist calls (set `CONTRIBUTION_ROLE_PARALLELISM=1` to reduce local memory pressure). For an Ollama server running on a Mac with Docker Desktop, configure `LLM_PROVIDER=ollama`, `OLLAMA_BASE_URL=http://host.docker.internal:11434`, and a locally installed model that supports tool calling using `LLM_MODEL`. Allow only trusted access to that server. Local model compatibility and output quality vary; start with a small scope.

## Opt-in monitoring

- In Contributions, save a watch for any allowlisted repository (6, 12, or 24 hours). The worker samples public issues at scheduled intervals while running. Watches retain the last successful snapshot, next check, and any verification error; disable a watch by removing it.
- After publishing a reviewed patch to **your fork** and manually opening an upstream PR yourself, enter its number on the run. The initial link verifies upstream repository/base branch, fork ID, published head branch, and linked GitHub author ID. Tracking then checks that exact GitHub PR's stable ID.
- Trackers refresh every six hours for open/draft PRs and daily for closed PRs. A verified merged PR stops polling. Errors preserve the last verified state; the tracker displays when it was checked. The dashboard counters cover up to the 100 most recently checked linked upstream PRs.
- A PostgreSQL lease prevents overlapping monitor claims; Redis imposes a shared read budget and a rate-limit cooldown. A delayed worker or GitHub rate limit can postpone checks. Monitoring never starts coding runs or performs upstream writes.

## API

- `GET /api/contributions/targets` – fixed allowlist and policy mode.
- `GET /api/contributions/issues?repository=<owner/name>` – read-only public GitHub issue discovery.
- `POST /api/contributions/runs` – authenticated explicit launch, with fork ID, issue number, human plan, and four required confirmations.
- `GET/PUT /api/contributions/watches`, `DELETE /api/contributions/watches/{watch_id}` – owner-scoped read-only issue schedules.
- `GET /api/contributions/tracks`, `PUT/DELETE /api/contributions/runs/{run_id}/upstream` – owner-scoped verified upstream PR tracking.
- Existing `/api/agent-runs` endpoints expose the optional verified context, validation, diff, approval, and publication status.

The account-level run lock prevents simultaneous duplicate contribution runs and preserves the existing active-run limit. Failed/cancelled/rejected runs may be retried after fresh verification; successful or in-progress runs block a duplicate. The normal run lifecycle, sandbox boundary, and approval checks remain authoritative. No issue bodies, comments, tokens or GitHub credentials are injected into the model task. Requests use public GitHub data with no user/installation token and can be rate-limited by GitHub.

## Limitations

- No autonomous issue claiming, coding, upstream submission, or automated maintainer responses. Scheduled discovery is opt-in and read-only.
- Specialist review is model-based guidance, not proof of correctness. It may block a valid patch; you can retry with a better focused human plan after fresh verification.
- The fork must be a public direct fork with identical default-branch HEAD. Sync manually before queuing; if it changes before checkout, the run fails without editing.
- GitHub's free unauthenticated API limit and search indexing may limit discovery. A successful preflight cannot prove that all competing work has been found.
- Existing offline Docker sandbox dependencies may not cover large ML projects; failed validation is not a publishable success. Prepare a suitable sandbox image using trusted dependencies before running real tasks.
- Only manually linked and verified upstream PRs count toward the dashboard tracker. This is not your complete GitHub contribution history.
