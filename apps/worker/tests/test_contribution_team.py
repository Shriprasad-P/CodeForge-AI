import asyncio
import json

import pytest

from app.services.contribution_workflow import ROLES, new_workflow, review_gate_ok
from src.agent.team import parse_advice, run_specialists
from src.agent.llm import FakeLLMProvider


@pytest.mark.parametrize("raw", ["", "not json", "{}", '{"status":"passed","summary":""}',
                                 '{"status":"passed","summary":"ok","extra":1}',
                                 '{"status":"maybe","summary":"ok"}'])
def test_invalid_advice_blocks(raw):
    assert parse_advice(raw)["status"] == "blocked"


def test_review_gate_requires_all_roles_and_exact_hash():
    contribution = {"workflow_version": 2}
    workflow = new_workflow()
    assert not review_gate_ok(contribution, workflow, "hash")
    workflow.update(phase="ready", reviewed_artifact_hash="hash",
                    roles={role: {"status": "passed"} for role in ROLES})
    assert review_gate_ok(contribution, workflow, "hash")
    assert not review_gate_ok(contribution, workflow, "other")
    workflow["roles"]["test_review"]["status"] = "blocked"
    assert not review_gate_ok(contribution, workflow, "hash")
    assert review_gate_ok({"workflow_version": 1}, None, "hash")


@pytest.mark.asyncio
@pytest.mark.parametrize("parallelism,peak_expected", [(1, 1), (2, 2)])
async def test_specialists_are_bounded_and_independent(parallelism, peak_expected):
    active = peak = 0

    class Advisor:
        async def advise(self, system, content):
            nonlocal active, peak
            active += 1
            peak = max(peak, active)
            try:
                assert json.loads(content)["task"] == "test"
                await asyncio.sleep(0.01)
                if "Role: Review the complete patch" in system:
                    raise RuntimeError("failure")
                return '{"status":"passed","summary":"checked"}'
            finally:
                active -= 1

    result = await run_specialists(Advisor(), ("test_review", "code_review"), {"task": "test"},
                                   timeout=2, max_chars=5000, parallelism=parallelism)
    assert peak == peak_expected
    assert result["test_review"]["status"] == "passed"
    assert result["code_review"]["status"] == "blocked"


@pytest.mark.asyncio
async def test_oversized_evidence_and_fake_provider_block():
    class NoCall:
        async def advise(self, *_):
            pytest.fail("oversized evidence was sent")
    assert (await run_specialists(NoCall(), ("code_review",), {"patch": "x" * 5000},
                                 timeout=1, max_chars=5000))["code_review"]["status"] == "blocked"
    assert (await run_specialists(FakeLLMProvider(), ("code_review",), {},
                                 timeout=1, max_chars=5000))["code_review"]["status"] == "blocked"


@pytest.mark.asyncio
async def test_specialist_timeout():
    class Slow:
        async def advise(self, *_):
            await asyncio.sleep(10)
    with pytest.raises(asyncio.TimeoutError):
        await run_specialists(Slow(), ("research", "test_plan"), {}, timeout=0.01, max_chars=5000)
