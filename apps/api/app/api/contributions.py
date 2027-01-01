"""Human-initiated, read-only discovery and bounded contribution run creation."""
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.agent_runs import _run_response
from app.auth.deps import get_db, require_current_user
from app.models.user import User
from app.schemas.agent_run import AgentRunResponse
from app.services import agent_run, contributions
from app.services import contribution_monitor as monitor
from app.services.github_client import GitHubClient

router = APIRouter(prefix="/api/contributions", tags=["contributions"])


class StartContribution(BaseModel):
    repository: str
    issue_number: int = Field(ge=1, le=2147483647)
    repository_connection_id: UUID
    plan: str = Field(min_length=40, max_length=3000)
    policy_reviewed: Literal[True]
    maintainer_agreed: Literal[True]
    duplicates_checked: Literal[True]
    reproduction_verified: Literal[True]

    @field_validator("plan")
    @classmethod
    def strip_plan(cls, value: str) -> str:
        if len(value.strip()) < 40:
            raise ValueError("Provide a concrete reproduction and implementation plan (at least 40 characters)")
        return value.strip()


@router.get("/targets")
async def targets(_: User = Depends(require_current_user)) -> list[dict]:
    return [{"repository": repository, **data,
             "guide_url": f"https://github.com/{repository}/blob/main/CONTRIBUTING.md"}
            for repository, data in contributions.TARGETS.items()]


@router.get("/issues")
async def issues(repository: str = Query(...), _: User = Depends(require_current_user)) -> list[dict]:
    return await contributions.discover(repository, GitHubClient())


@router.post("/runs", response_model=AgentRunResponse, status_code=status.HTTP_201_CREATED)
async def start_run(payload: StartContribution, user: User = Depends(require_current_user),
                    db: AsyncSession = Depends(get_db)) -> AgentRunResponse:
    task, context = await contributions.prepare(
        db, user=user, repository=payload.repository, issue_number=payload.issue_number,
        connection_id=payload.repository_connection_id, plan=payload.plan, client=GitHubClient())
    run = await agent_run.create_agent_run(
        db, user=user, repository_connection_id=payload.repository_connection_id,
        task=task, agent_session_id=None, contribution=context)
    return _run_response(run)


class WatchRequest(BaseModel):
    repository: str
    interval_hours: Literal[6, 12, 24] = 12


class TrackRequest(BaseModel):
    number: int = Field(ge=1, le=2147483647)


@router.get("/watches")
async def watches(user: User = Depends(require_current_user), db: AsyncSession = Depends(get_db)) -> list[dict]:
    return await monitor.list_watches(db, user.id)


@router.put("/watches")
async def save_watch(payload: WatchRequest, user: User = Depends(require_current_user),
                     db: AsyncSession = Depends(get_db)) -> dict:
    return await monitor.save_watch(db, user.id, payload.repository, payload.interval_hours)


@router.delete("/watches/{watch_id}", status_code=204)
async def delete_watch(watch_id: UUID, user: User = Depends(require_current_user),
                       db: AsyncSession = Depends(get_db)) -> Response:
    await monitor.remove_watch(db, user.id, watch_id)
    return Response(status_code=204)


@router.get("/tracks")
async def tracks(user: User = Depends(require_current_user), db: AsyncSession = Depends(get_db)) -> list[dict]:
    return await monitor.list_tracks(db, user.id)


@router.put("/runs/{run_id}/upstream")
async def attach_upstream(run_id: UUID, payload: TrackRequest, user: User = Depends(require_current_user),
                          db: AsyncSession = Depends(get_db)) -> dict:
    return await monitor.attach_track(db, user.id, run_id, payload.number, GitHubClient())


@router.delete("/runs/{run_id}/upstream", status_code=204)
async def delete_upstream(run_id: UUID, user: User = Depends(require_current_user),
                          db: AsyncSession = Depends(get_db)) -> Response:
    await monitor.remove_track(db, user.id, run_id)
    return Response(status_code=204)
