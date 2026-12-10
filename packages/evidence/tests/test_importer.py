"""Draft bundle import into the knowledge base (DES-012): unverified, idempotent, versioned.

Covers: REQ-024, REQ-026
"""

from pathlib import Path

from sqlalchemy import Engine, text

from vp_evidence.catalog import CatalogQuery, DatabaseCatalog, RecordStatus
from vp_evidence.drafts import load_bundle
from vp_evidence.importer import LITERATURE_PENDING, draft_record_id, import_bundle

REPO = Path(__file__).resolve().parents[3]
PGX = REPO / "kb" / "drafts" / "pgx_cyp2d6.json"
EQ = REPO / "kb" / "drafts" / "patient_equations.json"


def test_import_is_unverified_and_carries_provenance(engine: Engine) -> None:
    bundle = load_bundle(PGX)
    with engine.begin() as c:
        s = import_bundle(c, bundle)
        page = DatabaseCatalog().search(c, CatalogQuery(limit=500))
    assert (s.inserted, s.new_versions, s.unchanged) == (len(bundle.records), 0, 0)
    assert page.total == len(bundle.records)
    assert {e.status for e in page.items} == {RecordStatus.UNVERIFIED}
    star10 = next(e for e in page.items if e.entity_ref == "cyp2d6_star10")
    assert (star10.value, star10.extraction_method) == ("0.25", "assisted")
    assert star10.extracted_by == bundle.extracted_by
    assert star10.check_basis == "primary_text"
    assert star10.source.identifier == "10.1111/cts.12692"


def test_reimport_unchanged_does_nothing(engine: Engine) -> None:
    bundle = load_bundle(PGX)
    with engine.begin() as c:
        import_bundle(c, bundle)
        again = import_bundle(c, bundle)
        n = c.execute(text("SELECT count(*) FROM evidence.parameter_record")).scalar_one()
        n_src = c.execute(text("SELECT count(*) FROM evidence.source")).scalar_one()
    assert (again.inserted, again.new_versions, again.unchanged) == (0, 0, len(bundle.records))
    assert n == len(bundle.records)
    assert n_src == len(bundle.sources)


def test_changed_record_becomes_new_version(engine: Engine) -> None:
    bundle = load_bundle(PGX)
    changed = bundle.model_copy(
        update={
            "records": tuple(
                r.model_copy(update={"note": "edited"})
                if r.key == "cyp2d6_star10.activity_value"
                else r
                for r in bundle.records
            )
        }
    )
    with engine.begin() as c:
        import_bundle(c, bundle)
        s = import_bundle(c, changed)
        rid = draft_record_id(bundle.bundle_id, "cyp2d6_star10.activity_value")
        versions = c.execute(
            text(
                "SELECT version, change_note FROM evidence.parameter_record"
                " WHERE record_id = :r ORDER BY version"
            ),
            {"r": rid},
        ).all()
    assert (s.new_versions, s.unchanged) == (1, len(bundle.records) - 1)
    assert [v.version for v in versions] == [1, 2]
    assert versions[1].change_note.startswith("re-imported from draft bundle pgx_cyp2d6@")


def test_reported_intervals_become_distribution_records(engine: Engine) -> None:
    with engine.begin() as c:
        import_bundle(c, load_bundle(EQ))
        page = DatabaseCatalog().search(c, CatalogQuery(text="ckd_epi_2021_cr", limit=500))
    a2 = next(e for e in page.items if e.name == "a2")
    assert (a2.value_kind, a2.value, a2.ci_low, a2.ci_high, a2.ci_level) == (
        "distribution",
        "-1.2",
        "-1.211",
        "-1.189",
        "0.95",
    )


def test_imported_sources_point_to_unreviewed_licence(engine: Engine) -> None:
    with engine.begin() as c:
        import_bundle(c, load_bundle(PGX))
        row = c.execute(
            text("SELECT reviewed_by FROM evidence.licence WHERE licence_id = :l"),
            {"l": LITERATURE_PENDING},
        ).one()
        licences = (
            c.execute(text("SELECT DISTINCT licence_id FROM evidence.source")).scalars().all()
        )
    assert row.reviewed_by is None
    assert licences == [LITERATURE_PENDING]
