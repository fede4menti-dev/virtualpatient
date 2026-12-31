"""The hosted demo must only ever carry code that passed, and must not be able to cost money.

Covers: REQ-109

These read the workflow files rather than trusting a comment in them. Both properties are easy
to lose by accident: a `needs:` dropped while rearranging jobs would publish a red build to the
link a clinician was sent, and a missing instance cap would turn a traffic spike, or a loop,
into a bill on a card that is on file precisely because Cloud Run needs one.
"""

import pathlib
from typing import Any

import pytest
import yaml

WORKFLOWS = pathlib.Path(__file__).resolve().parents[2] / ".github" / "workflows"
CHECK_JOBS = {"python", "api-tests", "web"}
"""Every job that must pass before anything is published."""

REUSABLE_JOB_KEYS = frozenset(
    {"name", "needs", "if", "permissions", "uses", "with", "secrets", "strategy", "concurrency"}
)
"""All GitHub accepts on a job that calls a reusable workflow.

Anything else makes the WHOLE file invalid, and GitHub reports that as a failed run with no
logs and no job list, which is nearly undebuggable from the outside. `continue-on-error` on
such a job cost one red build that way; this catches the next one before it is pushed.
"""


def _load(name: str) -> dict[str, Any]:
    loaded: dict[str, Any] = yaml.safe_load((WORKFLOWS / name).read_text())
    return loaded


@pytest.fixture
def ci() -> dict[str, Any]:
    return _load("ci.yml")


def _publish_jobs(ci: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {n: j for n, j in ci["jobs"].items() if str(n).startswith("publish")}


def test_there_is_something_that_publishes(ci: dict[str, Any]) -> None:
    assert _publish_jobs(ci), "no publish job: the hosted demo would never update"


def test_nothing_publishes_until_every_check_passed(ci: dict[str, Any]) -> None:
    for name, job in _publish_jobs(ci).items():
        needs = set(job.get("needs") or [])
        missing = CHECK_JOBS - needs
        assert not missing, f"{name} publishes without waiting for {sorted(missing)}"


def test_the_checks_it_waits_for_all_exist(ci: dict[str, Any]) -> None:
    """A `needs:` on a renamed job is a gate that silently passes."""
    jobs = set(ci["jobs"])
    assert jobs >= CHECK_JOBS, f"missing jobs: {sorted(CHECK_JOBS - jobs)}"


def test_publishing_is_only_for_a_push_to_the_working_branch(ci: dict[str, Any]) -> None:
    for name, job in _publish_jobs(ci).items():
        condition = str(job.get("if", ""))
        assert "github.event_name == 'push'" in condition, f"{name} would publish a pull request"
        assert "refs/heads/" in condition, f"{name} would publish from any branch"


@pytest.mark.parametrize("workflow", ["ci.yml", "deploy-cloudrun.yml", "deploy-space.yml"])
def test_every_workflow_file_parses(workflow: str) -> None:
    assert _load(workflow)["jobs"], f"{workflow} has no jobs"


def test_jobs_that_call_a_workflow_carry_only_what_github_accepts(ci: dict[str, Any]) -> None:
    for name, job in ci["jobs"].items():
        if "uses" not in job:
            continue
        extra = set(job) - REUSABLE_JOB_KEYS
        assert not extra, f"{name} calls a workflow and cannot also carry {sorted(extra)}"


def test_the_deploy_is_granted_the_token_it_needs(ci: dict[str, Any]) -> None:
    """A called workflow cannot hold more permission than the job calling it."""
    caller = ci["jobs"]["publish-demo"].get("permissions") or {}
    assert caller.get("id-token") == "write", (
        "publish-demo must grant id-token: write, or the OIDC exchange cannot happen"
    )


def _deploy_run() -> str:
    steps = _load("deploy-cloudrun.yml")["jobs"]["deploy"]["steps"]
    return "\n".join(str(s.get("run", "")) for s in steps)


@pytest.mark.parametrize(
    ("flag", "why"),
    [
        ("--min-instances 0", "an idle demo must run nothing, or it is billed for doing nothing"),
        ("--max-instances 2", "without a cap, a burst or a loop becomes a bill"),
        ("--cpu 4", "the simulation forks four workers; fewer cores make it four times slower"),
        ("--execution-environment gen2", "gen1 cannot fork, so the workers would fail"),
        ("--cpu-boost", "it is free, and the first visitor after an idle spell pays the start-up"),
    ],
)
def test_the_deploy_carries_its_guards(flag: str, why: str) -> None:
    assert flag in _deploy_run(), f"{flag} is missing: {why}"


def test_the_deploy_skips_itself_until_it_is_set_up() -> None:
    """Merging this before the Google project exists must not turn CI red."""
    run = _deploy_run()
    assert "ready=no" in run, "nothing sets ready=no when GCP_* are unset"
    assert "ready=yes" in run, "nothing sets ready=yes once GCP_* are set"


def test_no_credential_is_stored_for_the_deploy() -> None:
    """Workload Identity Federation, not a key: a public repository must hold no Google key."""
    text = (WORKFLOWS / "deploy-cloudrun.yml").read_text()
    assert "workload_identity_provider" in text
    assert "credentials_json" not in text, "a stored service-account key is not acceptable here"
    assert "id-token: write" in text, "without this permission the OIDC exchange cannot work"
