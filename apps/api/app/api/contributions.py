"""Human-initiated, read-only discovery and bounded contribution run creation."""
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.agent_runs import _run_response
from app.auth.deps import get_db, require_current_user
from app.models.user import User
from app.schemas.agent_run import AgentRunResponse
from app.services import agent_run, contributions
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
