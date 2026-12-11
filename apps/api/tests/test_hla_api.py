"""Demo HLA endpoint (CPIC 2017 carbamazepine/oxcarbazepine tables).

Covers: REQ-045, REQ-052
"""

from fastapi.testclient import TestClient

from vp_api.app import create_app
from vp_api.settings import Settings

CLIENT = TestClient(
    create_app(
        Settings(oidc_issuer="i", oidc_audience="a", oidc_jwks_url="http://x/jwks", demo_mode=True),
        resolve_key=lambda _t: None,  # type: ignore[arg-type,return-value]
    )
)
URL = "/api/v1/demo/hla/assess"


def test_positive_b1502_gives_the_guideline_row_and_grade_d() -> None:
    r = CLIENT.post(URL, json={"drug": "carbamazepine", "genotypes": {"HLA-B*15:02": "positive"}})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["recommendations"][0] == {
        "text": "If patient is carbamazepine-naïve, do not use carbamazepine.",
        "classification": "Strong",
    }
    assert j["grade"] == "D"
    assert j["source_locator"] == "Table 2"


def test_lists_drugs_and_alleles() -> None:
    j = CLIENT.get("/api/v1/demo/hla/drugs").json()
    assert "abacavir" in j["drugs"]
    assert j["alleles"] == ["HLA-B*15:02", "HLA-A*31:01"]


def test_refuses_unknown_drugs_alleles_and_results() -> None:
    assert CLIENT.post(URL, json={"drug": "x", "genotypes": {}}).status_code == 422
    bad = {"drug": "carbamazepine", "genotypes": {"HLA-B*57:01": "positive"}}
    assert CLIENT.post(URL, json=bad).status_code == 422
    bad = {"drug": "carbamazepine", "genotypes": {"HLA-B*15:02": "maybe"}}
    assert CLIENT.post(URL, json=bad).status_code == 422
