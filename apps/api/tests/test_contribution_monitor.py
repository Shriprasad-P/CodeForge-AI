from datetime import timedelta
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import select, func

from app.db.session import get_session_factory
from app.models.agent_run import AgentRun, AgentRunStatus
from app.models.contribution import ContributionTrack, ContributionWatch
from app.models.github import GitHubAccount
from app.services import contributions, contribution_monitor as monitor
from test_agent_runs import _register, _seed_connection

REPO = "open-telemetry/opentelemetry-python"


@pytest.mark.asyncio
async def test_watch_schedule_snapshot_and_owner(app_client, monkeypatch):
    assert (await app_client.get("/api/contributions/watches")).status_code == 401
    await _register(app_client, f"watch-{uuid4().hex}@example.com")
    assert (await app_client.put("/api/contributions/watches", json={"repository": REPO, "interval_hours": 1})).status_code == 422
    response = await app_client.put("/api/contributions/watches", json={"repository": REPO, "interval_hours": 6})
    assert response.status_code == 200, response.text
    watch_id = response.json()["id"]
    snapshot = [{"number": 5, "title": "Sample"}]
    monkeypatch.setattr(contributions, "discover", AsyncMock(return_value=snapshot))
    assert await monitor.poll_one(object()) == "ok"
    assert await monitor.poll_one(object()) == "idle"
    watches = (await app_client.get("/api/contributions/watches")).json()
    assert watches[0]["issues"] == snapshot and watches[0]["last_checked_at"]
    factory = get_session_factory()
    async with factory() as db:
        assert await db.scalar(select(func.count()).select_from(AgentRun)) == 0
        row = await db.get(ContributionWatch, UUID(watch_id))
        row.next_check_at = monitor.now() - timedelta(minutes=1)
        await db.commit()
    monkeypatch.setattr(contributions, "discover", AsyncMock(side_effect=HTTPException(429, "limited")))
    assert await monitor.poll_one(object()) == "rate_limited"
    watches = (await app_client.get("/api/contributions/watches")).json()
    assert watches[0]["issues"] == snapshot and watches[0]["last_error"]
    await app_client.post("/api/auth/logout")
    await _register(app_client, f"other-{uuid4().hex}@example.com")
    assert (await app_client.get("/api/contributions/watches")).json() == []
    assert (await app_client.delete(f"/api/contributions/watches/{watch_id}")).status_code == 404


@pytest.mark.asyncio
async def test_verified_track_and_merge(app_client, monkeypatch):
    email = f"track-{uuid4().hex}@example.com"
    await _register(app_client, email)
    connection = await _seed_connection(email)
    result = await app_client.post("/api/agent-runs", json={"repository_connection_id": connection, "task": "Prepare patch."})
    assert result.status_code == 201
    run_id = UUID(result.json()["id"])
    path = f"/api/contributions/runs/{run_id}/upstream"
    assert (await app_client.put(path, json={"number": 42})).status_code == 409
    factory = get_session_factory()
    async with factory() as db:
        run = await db.get(AgentRun, run_id)
        run.contribution = {"repository": REPO, "base_branch": "main"}
        run.status = AgentRunStatus.succeeded
        run.publication_status = "published"
        run.github_pr_url = "https://github.com/fixture/sample-repo/pull/1"
        run.commit_sha = "a" * 40
        run.branch_name = "agent/test"
        db.add(GitHubAccount(user_id=run.user_id, github_user_id=123, github_login="fixture"))
        await db.commit()
    payload = {"id": 100, "number": 42, "state": "open", "merged": False,
               "base": {"ref": "main", "repo": {"full_name": REPO}},
               "head": {"ref": "agent/test", "repo": {"id": 8001}, "sha": "a" * 40},
               "user": {"id": 456}}
    monkeypatch.setattr(contributions, "public_get", AsyncMock(return_value=payload))
    assert (await app_client.put(path, json={"number": 42})).status_code == 409
    payload["user"]["id"] = 123
    response = await app_client.put(path, json={"number": 42})
    assert response.status_code == 200, response.text
    assert response.json()["state"] == "open"
    async with factory() as db:
        track = await db.get(ContributionTrack, run_id)
        track.next_check_at = monitor.now() - timedelta(minutes=1)
        await db.commit()
    payload.update(state="closed", merged=True)
    payload["head"]["repo"] = None  # fork can be deleted after verified attachment
    assert await monitor.poll_one(object()) == "ok"
    tracks = (await app_client.get("/api/contributions/tracks")).json()
    assert tracks[0]["state"] == "merged" and tracks[0]["next_check_at"] is None
    assert (await app_client.put(path, json={"number": 42})).status_code == 200
    await app_client.post("/api/auth/logout")
    await _register(app_client, f"other-{uuid4().hex}@example.com")
    assert (await app_client.get("/api/contributions/tracks")).json() == []
    assert (await app_client.delete(path)).status_code == 404
