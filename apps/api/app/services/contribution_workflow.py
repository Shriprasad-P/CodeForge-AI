"""Versioned contribution review gate shared by API and publication worker."""

WORKFLOW_VERSION = 2
ROLES = ("research", "test_plan", "coding", "validation", "test_review", "code_review")


def requires_team(contribution: dict | None) -> bool:
    return bool(contribution and contribution.get("workflow_version") == WORKFLOW_VERSION)


def new_workflow() -> dict:
    return {"phase": "queued", "roles": {role: {"status": "pending"} for role in ROLES}}


def review_gate_ok(contribution: dict | None, workflow: dict | None, artifact_hash: str | None) -> bool:
    """Only the versioned team workflow requires independent hash-bound reviews.

    Historical v1 runs retain their original immutable validation/approval rules.
    """
    if not requires_team(contribution):
        return True
    if not isinstance(workflow, dict) or not artifact_hash:
        return False
    roles = workflow.get("roles")
    return (
        workflow.get("phase") == "ready"
        and workflow.get("reviewed_artifact_hash") == artifact_hash
        and isinstance(roles, dict)
        and all(isinstance(roles.get(role), dict) and roles[role].get("status") == "passed" for role in ROLES)
    )
