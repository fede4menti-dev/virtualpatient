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


@pytest.mark.parametrize("workflow", ["ci.yml", "deploy-cloudrun.yml"])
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
        (
            "--cpu-boost",
            "a cold start is the worst thing a first reader meets; it is billed, not free",
        ),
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


# --- The build's own identity ----------------------------------------------------------------
#
# Cloud Build's default identity is the Compute Engine default service account, and in a Google
# Cloud organization created after 3 May 2024 that account is granted nothing automatically, so
# the build fails on reading its source, writing its log, or pushing the image, depending on an
# organization policy the setup script neither sets nor can see. Naming the account and granting
# it the documented three rights takes that policy out of the question. None of this could be
# tried from here: there is no Google Cloud account in this container, so these tests hold the
# shape of the setup against a future edit rather than proving the setup works.

ROOT = pathlib.Path(__file__).resolve().parents[2]
SETUP = ROOT / "deploy" / "cloudrun" / "setup.sh"
BUILD_ROLES = (
    "roles/logging.logWriter",  # write the build log; CLOUD_LOGGING_ONLY needs it
    "roles/storage.objectViewer",  # read the uploaded source tarball
    "roles/artifactregistry.writer",  # push the image, which happens as THIS account
)
REQUIRED_APIS = (
    "iam.googleapis.com",  # without it, creating a service account fails
    "cloudresourcemanager.googleapis.com",  # without it, the IAM bindings fail
    "compute.googleapis.com",  # Cloud Run falls back to the Compute Engine default account
    "run.googleapis.com",
    "cloudbuild.googleapis.com",
    "artifactregistry.googleapis.com",
    "iamcredentials.googleapis.com",
    "sts.googleapis.com",
)


def test_the_build_does_not_run_as_whatever_account_google_defaults_to() -> None:
    deploy = (WORKFLOWS / "deploy-cloudrun.yml").read_text()
    assert "--service-account" in deploy, "the build submit names no service account"
    assert "GCP_BUILD_ACCOUNT" in deploy, "the build account is not read from a variable"


def test_the_deploy_waits_until_the_build_account_is_set_too() -> None:
    # A half-configured repository must skip rather than fail: the variables arrive one command
    # at a time, and a push in between should not turn CI red.
    deploy = (WORKFLOWS / "deploy-cloudrun.yml").read_text()
    guard = deploy[deploy.index("id: configured") : deploy.index("ready=yes")]
    assert "BUILD_ACCOUNT" in guard, "the readiness check ignores the build account"


def test_setup_makes_the_build_account_and_grants_it_what_a_build_needs() -> None:
    setup = SETUP.read_text()
    assert "virtualpatient-build" in setup, "no build account is created"
    for role in BUILD_ROLES:
        assert role in setup, f"the build account is not granted {role}"


def test_setup_turns_on_every_service_it_depends_on() -> None:
    setup = SETUP.read_text()
    for api in REQUIRED_APIS:
        assert api in setup, f"{api} is never enabled, so a fresh project fails"


def test_stored_images_are_bounded() -> None:
    # Storage is the one charge that does not scale to zero, and every push tags a new image.
    setup = SETUP.read_text()
    assert "set-cleanup-policies" in setup, "nothing ever deletes an old image"


def test_the_build_does_not_upload_the_whole_working_tree() -> None:
    ignore = (ROOT / ".gcloudignore").read_text()
    for path in (".git/", "node_modules/", ".venv/"):
        assert path in ignore, f"{path} is uploaded to the build's staging bucket on every push"


def test_the_docs_do_not_call_removing_the_instance_cap_a_hard_stop() -> None:
    """``--max-instances 0`` removes the limit and reverts to 100; it does not stop anything.

    This document said it was the way to take the service offline, which is backwards: someone
    following it to stop a bill would have uncapped the service instead. The test is here
    because the mistake reads as sensible and could be reintroduced by anyone.
    """
    hosting = (ROOT / "docs" / "HOSTING.md").read_text()
    for line in hosting.splitlines():
        if "--max-instances 0" not in line:
            continue
        lowered = line.lower()
        assert "do **not**" in lowered or "not a hard stop" in lowered, line
