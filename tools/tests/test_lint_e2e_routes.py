"""The browser-test URL guard must catch a mock the app never calls.

Covers: REQ-107

A guard nobody has seen fail is a guard nobody knows works, and this one exists because
the mistake it catches (M-55) hid for a whole commit behind a demo server that happened
to be running.
"""

from vp_tools.lint_e2e_routes import _same, app_urls


def test_it_knows_the_app_urls() -> None:
    urls = app_urls()
    assert "/api/v1/demo/clinician/interaction" in urls
    assert "/api/v1/demo/published-pd" in urls
    # Built from a base constant and an id, so only template resolution finds it.
    assert "/api/v1/patients/*/runs" in urls


def test_a_path_the_app_never_calls_is_not_mistaken_for_one_it_does() -> None:
    urls = app_urls()
    typo = "/api/v1/demo/interaction"
    assert not any(_same(u, typo) or u.startswith(typo + "/") for u in urls)


def test_an_id_in_a_mock_matches_the_app_s_own_placeholder() -> None:
    assert _same("/api/v1/patients/*/runs", "/api/v1/patients/abc123/runs")
    assert not _same("/api/v1/patients/*/runs", "/api/v1/patients/abc123/versions")


def test_a_shorter_or_longer_path_is_not_the_same_path() -> None:
    assert not _same("/api/v1/demo/pd", "/api/v1/demo/pd/models")
    assert not _same("/api/v1/demo/pd/models", "/api/v1/demo/pd")
