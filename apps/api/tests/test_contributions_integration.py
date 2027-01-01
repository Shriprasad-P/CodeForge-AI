"""Exercise actual DB transaction and existing approval endpoint in CI."""
from hashlib import sha256
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select

from app.db.session import get_session_factory
from app.models.agent_run import AgentRun, AgentRunStatus
from app.models.outbox import OutboxEvent
from app.services import contributions
from app.services.contribution_workflow import new_workflow, ROLES
from test_agent_runs import _register, _seed_connection


@pytest.mark.asyncio
async def test_contribution_is_authenticated_and_uses_durable_agent_pipeline(app_client, monkeypatch):
    repository = "open-telemetry/opentelemetry-python"
    assert (await app_client.get("/api/contributions/targets")).status_code == 401
    assert (await app_client.get(f"/api/contributions/issues?repository={repository}")).status_code == 401
    payload = dict(repository=repository, issue_number=123, repository_connection_id=str(uuid4()),
                   plan="A detailed reproduction and maintainer-approved plan.",
                   policy_reviewed=True, maintainer_agreed=True, duplicates_checked=True,
                   reproduction_verified=True)
    assert (await app_client.post("/api/contributions/runs", json=payload)).status_code == 401

    email = f"contribution-{uuid4().hex[:8]}@example.com"
    await _register(app_client, email)
    payload["repository_connection_id"] = await _seed_connection(email)
    context = dict(repository=repository, issue_number=123, base_branch="main", base_sha="a" * 40, workflow_version=2)
    monkeypatch.setattr(contributions, "prepare", AsyncMock(return_value=("Scoped task", context)))
    response = await app_client.post("/api/contributions/runs", json=payload)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["contribution"] == context and body["status"] == "queued"
    assert body["contribution_workflow"] == new_workflow()
    assert (await app_client.post("/api/contributions/runs", json=payload)).status_code == 409

    factory = get_session_factory()
    async with factory() as db:
        run = await db.get(AgentRun, UUID(body["id"]))
        assert run.contribution == context
        event = await db.scalar(select(OutboxEvent).where(OutboxEvent.aggregate_id == run.id))
        assert event is not None and event.event_type == "agent_run.requested"
        run.status = AgentRunStatus.awaiting_approval
        run.diff_truncated = True
        await db.commit()

    approval = await app_client.post(f"/api/agent-runs/{body['id']}/approve", json={
        "artifact_hash": "a" * 64, "artifact_version": 1, "base_commit_sha": "a" * 40,
    })
    assert approval.status_code == 409
    assert "truncated" in approval.json()["detail"]
    diff = b"diff --git a/README.md b/README.md\n"
    digest = sha256(diff).hexdigest()
    async with factory() as db:
        run = await db.get(AgentRun, UUID(body["id"]))
        run.diff_truncated = False
        run.diff_hash = digest
        run.diff_text = diff.decode()
        run.publication_artifact = diff
        run.publication_artifact_hash = digest
        run.publication_artifact_size = len(diff)
        run.publication_artifact_version = 1
        run.publication_change_manifest = [{"path": "README.md", "change_type": "modified"}]
        run.publication_artifact_status = "ready"
        run.validation = {"ok": True, "command": ["pytest"]}
        run.validation_artifact_hash = digest
        run.base_commit_sha = "a" * 40
        await db.commit()
    request = {"artifact_hash": digest, "artifact_version": 1, "base_commit_sha": "a" * 40}
    approval = await app_client.post(f"/api/agent-runs/{body['id']}/approve", json=request)
    assert approval.status_code == 409
    assert "reviews" in approval.json()["detail"]
    async with factory() as db:
        run = await db.get(AgentRun, UUID(body["id"]))
        run.contribution_workflow = {"phase": "ready", "reviewed_artifact_hash": digest,
                                     "roles": {role: {"status": "passed"} for role in ROLES}}
        await db.commit()
    approval = await app_client.post(f"/api/agent-runs/{body['id']}/approve", json=request)
    assert approval.status_code == 200, approval.text
    await app_client.post("/api/auth/logout")
    await _register(app_client, f"other-{uuid4().hex[:8]}@example.com")
    assert (await app_client.get(f"/api/agent-runs/{body['id']}")).status_code == 404
