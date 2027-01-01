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

1. Migrate the control-plane database with `alembic upgrade head` from `apps/api` (migration 0011 adds nullable contribution context to agent runs).
2. Configure the existing [GitHub App](github-app.md) and a real supported LLM (`openai` or `ollama`); the fake/demo provider is not accepted for contribution runs.
3. Set `SANDBOX_CHECKOUT_MODE=github` and keep `SANDBOX_NETWORK_DISABLED=true`. Configure identical settings for API and worker.
4. Fork an allowed upstream repository into your linked personal GitHub account, sync its default branch, grant the app access to the fork, and connect it from Repositories.
5. Open **Contributions**. Choose a repository and click **Find issues**. The sample is limited to 50 recent, unassigned, open issues; pull requests and locked issues are excluded. The score is a deterministic label heuristic, not maintainer approval, issue difficulty, or a prediction of merge probability.
6. Read the issue and linked discussions. Confirm a concrete use case and the implementation direction with maintainers yourself; check for competing pull requests. Choose an issue or enter its number. Supply your own reproduction evidence and focused plan, choose the fork, and confirm all four checklist items.
7. **Verify & queue agent run** rechecks issue status, assignees, a bounded timeline and a competing-PR search; verifies the connected fork's identity and parent; verifies its default-branch SHA equals upstream; and saves the verified context alongside the existing agent run and durable outbox event. The checkout worker rejects a moved base before entering its sandbox. These checks are conservative heuristics, not a guarantee that another contributor is not working on an issue.
8. In **Coding agent**, inspect actual validation output and the diff. A truncated contribution diff cannot be approved. Approve only a focused, understandable, tested change. Existing immutable-artifact publication opens a PR **in your own fork**.
9. If the fork review is satisfactory, recheck upstream policy, issue status and branch divergence. Use the upstream Compare page (select compare across forks and the published branch), and write any upstream PR description and discussion replies yourself. You are responsible for disclosure, scope, testing and responding to maintainers. No upstream PR is opened automatically.

## API

- `GET /api/contributions/targets` – fixed allowlist and policy mode.
- `GET /api/contributions/issues?repository=<owner/name>` – read-only public GitHub issue discovery.
- `POST /api/contributions/runs` – authenticated explicit launch, with fork ID, issue number, human plan, and four required confirmations.
- Existing `/api/agent-runs` endpoints expose the optional verified context, validation, diff, approval, and publication status.

The account-level run lock prevents simultaneous duplicate contribution runs and preserves the existing active-run limit. Failed/cancelled/rejected runs may be retried after fresh verification; successful or in-progress runs block a duplicate. The normal run lifecycle, sandbox boundary, and approval checks remain authoritative. No issue bodies, comments, tokens or GitHub credentials are injected into the model task. Requests use public GitHub data with no user/installation token and can be rate-limited by GitHub.

## Limitations

- The worker uses one existing bounded coding loop per run, not separate model agents per stage. Concurrency remains subject to existing worker settings.
- No autonomous background hunting, issue claiming, upstream submission, or automated maintainer responses.
- The fork must be a public direct fork with identical default-branch HEAD. Sync manually before queuing; if it changes before checkout, the run fails without editing.
- GitHub's free unauthenticated API limit and search indexing may limit discovery. A successful preflight cannot prove that all competing work has been found.
- Existing offline Docker sandbox dependencies may not cover large ML projects; failed validation is not a publishable success. Prepare a suitable sandbox image using trusted dependencies before running real tasks.
- The recent runs list shows local runs and fork PRs, not upstream merge status or contribution counts.
