"""Settings for the published PK/PD demo, shared by its tests.

Here rather than in a test file so two test modules can import one definition of the demo's
bundle paths; nothing in the running app imports it.
"""

from pathlib import Path

from vp_api.settings import Settings

REPO = Path(__file__).resolve().parents[4]
DRAFTS = REPO / "kb" / "drafts"

SETTINGS = Settings(
    oidc_issuer="i",
    oidc_audience="a",
    oidc_jwks_url="http://x/jwks",
    demo_mode=True,
    draft_bundle=str(DRAFTS / "patient_equations.json"),
    pgx_bundle=str(DRAFTS / "pgx_cyp2d6.json"),
    physiology_bundle=str(DRAFTS / "physiology_adult_reference.json"),
    drug_bundle=str(DRAFTS / "drug_midazolam.json"),
    poppk_bundle=str(DRAFTS / "poppk_vancomycin.json"),
    published_pd_bundle=str(DRAFTS / "poppkpd_mepolizumab.json"),
    reference_bundle=str(DRAFTS / "reference_intervals.json"),
    evidence_bundles=tuple(str(p) for p in sorted(DRAFTS.glob("*.json"))),
)
