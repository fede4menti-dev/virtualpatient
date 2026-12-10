"""CYP2D6 preview endpoint: off without demo mode, answers from the draft bundle, never guesses.

Covers: REQ-034
"""

from pathlib import Path

from fastapi.testclient import TestClient

from vp_api.app import create_app
from vp_api.settings import Settings

BUNDLE = Path(__file__).resolve().parents[3] / "kb" / "drafts" / "pgx_cyp2d6.json"
URL = "/api/v1/demo/pgx/cyp2d6"


def client(demo: bool) -> TestClient:
    s = Settings(
        oidc_issuer="i",
        oidc_audience="a",
        oidc_jwks_url="http://x/jwks",
        demo_mode=demo,
        pgx_bundle=str(BUNDLE),
    )
    return TestClient(create_app(s, resolve_key=lambda _t: None))  # type: ignore[arg-type,return-value]


def test_off_without_demo_mode() -> None:
    assert client(False).post(URL, json={"diplotype": "*1/*1"}).status_code == 404


def test_normal_metabolizer_with_working_and_sources() -> None:
    d = client(True).post(URL, json={"diplotype": "*1/*10"}).json()
    assert d["status"] == "ok"
    assert d["phenotype"] == "normal metabolizer"
    assert d["activity_score"] == "1.25"
    assert d["working"] == "AS = *1 (1) + *10 (0.25) = 1.25"
    assert d["grade"] == "C"
    assert {r["citation_doi"] for r in d["records"]} == {"10.1111/cts.12692"}
    assert {r["key"] for r in d["records"]} >= {"cyp2d6_star10.activity_value"}


def test_indeterminate_copy_number_lists_possibilities() -> None:
    d = client(True).post(URL, json={"diplotype": "*10xN/*4"}).json()
    assert d["status"] == "ok"
    assert d["phenotype"] is None
    assert d["possible"] == [
        "intermediate metabolizer",
        "normal metabolizer",
        "ultrarapid metabolizer",
    ]


def test_unknown_allele_and_invalid_text_are_reported() -> None:
    c = client(True)
    u = c.post(URL, json={"diplotype": "*1/*17"}).json()
    assert u["status"] == "unknown_allele"
    assert u["phenotype"] is None
    assert "*17" in u["message"]
    bad = c.post(URL, json={"diplotype": "CYP2D6 normal"}).json()
    assert bad["status"] == "invalid"
