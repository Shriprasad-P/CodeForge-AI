"""Opt-in discovery schedules and verified, read-only upstream PR tracking.

The monitor never creates agent runs or performs a GitHub write. Claims are
short-lived leases in PostgreSQL; slow I/O occurs outside each transaction.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_session_factory
from app.models.agent_run import AgentRun, AgentRunStatus
from app.models.contribution import ContributionTrack, ContributionWatch
from app.models.github import GitHubAccount, RepositoryConnection
from app.models.user import User
from app.services import contributions
from app.services.github_client import GitHubClient

INTERVALS = (6, 12, 24)


def now() -> datetime:
    return datetime.now(timezone.utc)


def watch_response(row: ContributionWatch) -> dict:
    return {"id": row.id, "repository": row.repository, "interval_hours": row.interval_hours,
            "issues": row.issues or [], "last_checked_at": row.last_checked_at,
            "next_check_at": row.next_check_at, "last_error": row.last_error}


def track_response(row: ContributionTrack) -> dict:
    return {"run_id": row.id, "repository": row.repository, "number": row.number,
            "url": f"https://github.com/{row.repository}/pull/{row.number}", "state": row.state,
            "head_sha": row.head_sha, "last_checked_at": row.last_checked_at,
            "next_check_at": row.next_check_at, "last_error": row.last_error}


async def list_watches(db: AsyncSession, user_id: UUID) -> list[dict]:
    rows = await db.scalars(select(ContributionWatch).where(ContributionWatch.user_id == user_id)
                            .order_by(ContributionWatch.repository))
    return [watch_response(row) for row in rows]


async def save_watch(db: AsyncSession, user_id: UUID, repository: str, interval_hours: int) -> dict:
    contributions.target(repository)
    if interval_hours not in INTERVALS:
        raise HTTPException(422, "Choose a 6, 12 or 24 hour interval")
    statement = insert(ContributionWatch).values(
        id=uuid4(), user_id=user_id, repository=repository, interval_hours=interval_hours,
        next_check_at=now(),
    ).on_conflict_do_update(
        index_elements=["user_id", "repository"],
        set_={"interval_hours": interval_hours, "next_check_at": now(), "claim_token": None, "updated_at": now()},
    ).returning(ContributionWatch)
    row = await db.scalar(statement)
    await db.commit()
    return watch_response(row)


async def remove_watch(db: AsyncSession, user_id: UUID, watch_id: UUID) -> None:
    result = await db.execute(delete(ContributionWatch).where(
        ContributionWatch.id == watch_id, ContributionWatch.user_id == user_id))
    if not result.rowcount:
        raise HTTPException(404, "Watch not found")
    await db.commit()


def parse_pr(repository: str, number: int, payload: dict, expected_id: int | None = None) -> dict:
    """Verify the stable identity and state from GitHub, not a supplied URL or PR body."""
    if not isinstance(payload, dict):
        raise HTTPException(502, "Unexpected GitHub pull request response")
    base = payload.get("base") or {}
    base_repo = base.get("repo") or {}
    pr_id = payload.get("id")
    sha = (payload.get("head") or {}).get("sha") or ""
    if (payload.get("number") != number or str(base_repo.get("full_name", "")).lower() != repository
            or type(pr_id) is not int or pr_id < 1 or (expected_id is not None and pr_id != expected_id)
            or not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{40}", sha)
            or payload.get("state") not in {"open", "closed"} or type(payload.get("merged")) is not bool):
        raise HTTPException(409, "GitHub pull request identity or status could not be verified")
    state = "merged" if payload["merged"] else "closed" if payload["state"] == "closed" else "draft" if payload.get("draft") is True else "open"
    return {"github_pr_id": pr_id, "head_sha": sha, "state": state}


def verify_pr_origin(payload: dict, run: AgentRun, fork: RepositoryConnection, account: GitHubAccount) -> None:
    head = payload.get("head") or {}
    head_repo = head.get("repo") or {}
    if (head_repo.get("id") != fork.github_repository_id or head.get("ref") != run.branch_name
            or (payload.get("base") or {}).get("ref") != run.contribution["base_branch"]
            or (payload.get("user") or {}).get("id") != account.github_user_id):
        raise HTTPException(409, "Upstream PR must be opened by your linked GitHub user from the published fork branch")


def next_track_check(state: str, checked_at: datetime) -> datetime | None:
    if state == "merged":
        return None
    return checked_at + timedelta(hours=24 if state == "closed" else 6)


async def attach_track(db: AsyncSession, user_id: UUID, run_id: UUID, number: int, client: GitHubClient) -> dict:
    run = await db.scalar(select(AgentRun).where(AgentRun.id == run_id, AgentRun.user_id == user_id))
    if not run:
        raise HTTPException(404, "Contribution run not found")
    if (not run.contribution or not run.github_pr_url or not run.branch_name or not run.commit_sha
            or run.status != AgentRunStatus.succeeded or run.publication_status != "published"):
        raise HTTPException(409, "Publish the reviewed contribution to your fork before tracking an upstream PR")
    repository = run.contribution["repository"]
    contributions.target(repository)
    fork = await db.scalar(select(RepositoryConnection).where(
        RepositoryConnection.id == run.repository_connection_id, RepositoryConnection.user_id == user_id))
    account = await db.scalar(select(GitHubAccount).where(GitHubAccount.user_id == user_id))
    if not fork or not account:
        raise HTTPException(409, "Linked fork and GitHub identity are required")
    payload = await contributions.public_get(client, f"/repos/{repository}/pulls/{number}")
    existing = await db.scalar(select(ContributionTrack).where(
        ContributionTrack.id == run_id, ContributionTrack.user_id == user_id))
    if existing and existing.number != number:
        raise HTTPException(409, "Remove the existing upstream tracker before linking a different PR")
    values = parse_pr(repository, number, payload, existing.github_pr_id if existing else None)
    if not existing:
        verify_pr_origin(payload, run, fork, account)
    checked_at = now()
    values.update(repository=repository, number=number, last_checked_at=checked_at,
                  next_check_at=next_track_check(values["state"], checked_at), claim_token=None,
                  last_error=None, updated_at=checked_at)
    # Only one monitor per run; replacing an existing link requires explicit removal.
    statement = insert(ContributionTrack).values(id=run_id, user_id=user_id, **values).on_conflict_do_update(
        index_elements=["id"], set_=values,
        where=(ContributionTrack.user_id == user_id) & (ContributionTrack.number == number)
        & (ContributionTrack.github_pr_id == values["github_pr_id"]),
    ).returning(ContributionTrack)
    try:
        row = await db.scalar(statement)
        if row is None:
            raise HTTPException(409, "Remove the existing upstream tracker before linking a different PR")
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(409, "This upstream PR is already tracked") from exc
    return track_response(row)


async def list_tracks(db: AsyncSession, user_id: UUID) -> list[dict]:
    rows = await db.scalars(select(ContributionTrack).where(ContributionTrack.user_id == user_id)
                            .order_by(ContributionTrack.last_checked_at.desc()).limit(100))
    return [track_response(row) for row in rows]


async def remove_track(db: AsyncSession, user_id: UUID, run_id: UUID) -> None:
    result = await db.execute(delete(ContributionTrack).where(
        ContributionTrack.id == run_id, ContributionTrack.user_id == user_id))
    if not result.rowcount:
        raise HTTPException(404, "Upstream tracker not found")
    await db.commit()


async def poll_one(client: GitHubClient) -> str:
    """Claim at most one due read for an active user and persist its verified result.

    A lease advances the due time temporarily. If the process dies, the job is
    sampled again after five minutes; stale workers cannot overwrite newer state.
    """
    factory = get_session_factory()
    checked_at = now()
    async with factory() as db:
        candidates = []
        for model in (ContributionWatch, ContributionTrack):
            row = await db.scalar(select(model).join(User, User.id == model.user_id).where(
                model.next_check_at <= checked_at, User.is_active.is_(True))
                .order_by(model.next_check_at).limit(1).with_for_update(of=model, skip_locked=True))
            if row is not None:
                candidates.append(row)
        if not candidates:
            return "idle"
        row = min(candidates, key=lambda item: item.next_check_at)
        model = type(row)
        id_, repository, token = row.id, row.repository, uuid4().hex
        watch = isinstance(row, ContributionWatch)
        interval = row.interval_hours if watch else 6
        number, pr_id = (None, None) if watch else (row.number, row.github_pr_id)
        row.claim_token = token
        row.next_check_at = checked_at + timedelta(minutes=5)
        await db.commit()
    outcome = "ok"
    try:
        if watch:
            items = await contributions.discover(repository, client)
            values = {"issues": items, "next_check_at": now() + timedelta(hours=interval)}
        else:
            contributions.target(repository)
            payload = await contributions.public_get(client, f"/repos/{repository}/pulls/{number}")
            values = parse_pr(repository, number, payload, pr_id)
            values["next_check_at"] = next_track_check(values["state"], now())
        values.update(last_checked_at=now(), last_error=None)
    except Exception as exc:
        limited = isinstance(exc, HTTPException) and exc.status_code == 429
        outcome = "rate_limited" if limited else "failed"
        # Preserve the last verified snapshot/state. Never infer closure on an error.
        values = {"last_error": "GitHub rate limit; retry later." if limited else "Could not verify GitHub data; retry later.",
                  "next_check_at": now() + timedelta(hours=1)}
    async with factory() as db:
        await db.execute(update(model).where(model.id == id_, model.claim_token == token)
                         .values(**values, claim_token=None))
        await db.commit()
    return outcome
