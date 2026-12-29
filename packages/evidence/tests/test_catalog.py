"""Evidence catalog (P0-18): draft bundles and the database give the same view.

Database tests use fixture records with arbitrary values (not evidence) and need
VP_TEST_ADMIN_URL, like the other integrity tests.

Covers: REQ-084, REQ-025, REQ-021
"""

import json
import uuid
from pathlib import Path

import pytest
from sqlalchemy import Engine

from vp_db.testing import act, add_record, seed_source
from vp_evidence.catalog import (
    CatalogQuery,
    DatabaseCatalog,
    DraftCatalog,
    EvidenceRuleViolation,
    RecordStatus,
    VerificationAction,
    parse_db_id,
)

REPO = Path(__file__).resolve().parents[3]
BUNDLES = sorted((REPO / "kb" / "drafts").glob("*.json"))


# ---------------------------------------------------------------- drafts


def test_draft_catalog_lists_every_record_as_unverified() -> None:
    # Page through: the pass must not depend on how many records exist (M-16, M-20).
    cat = DraftCatalog(BUNDLES)
    n = sum(len(json.loads(p.read_text())["records"]) for p in BUNDLES)
    items = []
    while True:
        page = cat.search(CatalogQuery(limit=100, offset=len(items)))
        assert page.total == n
        if not page.items:
            break
        items.extend(page.items)
    assert len(items) == n == len({e.id for e in items})
    assert {e.status for e in items} == {RecordStatus.UNVERIFIED}
    assert all(e.store == "draft" and e.source_locator for e in items)


def test_draft_entry_carries_source_and_locator() -> None:
    cat = DraftCatalog(BUNDLES)
    e = cat.get("draft:pgx_cyp2d6:cyp2d6_phenotype.nm_lower")
    assert e is not None
    assert (e.entity_ref, e.name, e.value, e.unit) == (
        "cyp2d6_phenotype",
        "nm_lower",
        "1.25",
        "dimensionless",
    )
    assert e.source.identifier == "10.1111/cts.12692"
    assert "Table 3" in e.source_locator
    assert e.dosing_critical
    assert e.bundle is not None
    assert e.bundle.startswith("pgx_cyp2d6@")


def test_draft_search_text_status_and_type() -> None:
    cat = DraftCatalog(BUNDLES)
    hits = cat.search(CatalogQuery(text="cyp2d6 star10"))
    assert [e.name for e in hits.items] == ["activity_value"]
    assert cat.search(CatalogQuery(status=RecordStatus.VERIFIED)).total == 0
    thresholds = cat.search(CatalogQuery(entity_type="threshold"))
    assert thresholds.total >= 2
    assert all(e.entity_type == "threshold" for e in thresholds.items)


def test_a_parameter_key_pasted_whole_finds_its_record() -> None:
    """The screens print a parameter as ``entity.name``; the search must take it back.

    Every results screen names a parameter the way the knowledge base does, dot and all
    ("vancomycin.cl_typical"). A reader who copies that line and pastes it into the
    evidence search is asking for exactly one record, and used to get none, because the
    entity and the name were matched separately and nothing held the two joined
    (docs/FAULT_LIST.md F-193).
    """
    cat = DraftCatalog(BUNDLES)
    one = cat.search(CatalogQuery(text="cyp2d6_star10.activity_value"))
    assert [e.id for e in one.items] == ["draft:pgx_cyp2d6:cyp2d6_star10.activity_value"]
    # The two halves still work on their own, and so does a key inside a longer query.
    assert cat.search(CatalogQuery(text="activity_value")).total >= 1
    assert cat.search(CatalogQuery(text="cyp2d6_star10")).total >= 1


def test_draft_paging() -> None:
    cat = DraftCatalog(BUNDLES)
    first = cat.search(CatalogQuery(limit=5))
    second = cat.search(CatalogQuery(limit=5, offset=5))
    assert len(first.items) == 5
    assert not {e.id for e in first.items} & {e.id for e in second.items}


def test_unknown_id_is_none_and_empty_catalog_refused() -> None:
    assert DraftCatalog(BUNDLES).get("draft:nope:x.y") is None
    with pytest.raises(ValueError, match="at least one"):
        DraftCatalog([])


def test_duplicate_bundle_refused() -> None:
    with pytest.raises(ValueError, match="duplicate"):
        DraftCatalog([BUNDLES[0], BUNDLES[0]])


def test_parse_db_id() -> None:
    rid = str(uuid.uuid4())
    assert parse_db_id(f"{rid}@3") == (rid, 3)
    for bad in ("x@1", f"{rid}", f"{rid}@", f"{rid}@v1", "draft:a:b.c"):
        assert parse_db_id(bad) is None


# ---------------------------------------------------------------- database


def test_db_catalog_shows_latest_version_and_derived_status(engine: Engine) -> None:
    cat = DatabaseCatalog(include_fixtures=True)
    with engine.begin() as c:
        src = seed_source(c)
        rid = add_record(c, src, name="clearance", entity_ref="drug_x", value="2.5")
        add_record(c, src, record_id=rid, version=2, change_note="corrected", value="3.5")
        page = cat.search(c, CatalogQuery())
    assert page.total == 1
    (e,) = page.items
    assert (e.version, e.value, e.status, e.store) == (
        2,
        "3.5",
        RecordStatus.UNVERIFIED,
        "database",
    )


def test_db_catalog_hides_fixtures_by_default(engine: Engine) -> None:
    with engine.begin() as c:
        add_record(c, seed_source(c))
        assert DatabaseCatalog().search(c, CatalogQuery()).total == 0


def test_db_search_filters(engine: Engine) -> None:
    cat = DatabaseCatalog(include_fixtures=True)
    with engine.begin() as c:
        src = seed_source(c)
        a = add_record(c, src, name="fu_plasma", entity_ref="midazolam", entity_type="drug")
        add_record(c, src, name="abundance", entity_ref="cyp3a4", entity_type="enzyme")
        act(c, a, "bob", "verify")
        assert [e.name for e in cat.search(c, CatalogQuery(text="midazolam")).items] == [
            "fu_plasma"
        ]
        assert cat.search(c, CatalogQuery(entity_type="enzyme")).total == 1
        verified = cat.search(c, CatalogQuery(status=RecordStatus.VERIFIED))
        assert [e.entity_ref for e in verified.items] == ["midazolam"]


def test_db_search_takes_a_parameter_key_pasted_whole(engine: Engine) -> None:
    # Covers: REQ-023
    # The same fault as the draft catalogue's: the screens print "entity.name" and a reader
    # pastes it back (docs/FAULT_LIST.md F-193).
    cat = DatabaseCatalog(include_fixtures=True)
    with engine.begin() as c:
        src = seed_source(c)
        add_record(c, src, name="fu_plasma", entity_ref="midazolam", entity_type="drug")
        add_record(c, src, name="abundance", entity_ref="cyp3a4", entity_type="enzyme")
        hits = cat.search(c, CatalogQuery(text="midazolam.fu_plasma"))
        assert [e.name for e in hits.items] == ["fu_plasma"]


def test_db_verify_by_second_person(engine: Engine) -> None:
    cat = DatabaseCatalog(include_fixtures=True)
    with engine.begin() as c:
        rid = add_record(c, seed_source(c), extracted_by="alice")
        e = cat.act(
            c, entry_id=f"{rid}@1", actor="bob", action=VerificationAction.VERIFY, comment=None
        )
    assert e.status == RecordStatus.VERIFIED


def test_db_two_person_rule_surfaces_as_violation(engine: Engine) -> None:
    cat = DatabaseCatalog(include_fixtures=True)
    with engine.begin() as c:
        rid = add_record(c, seed_source(c), extracted_by="alice", dosing_critical=True)
        with pytest.raises(EvidenceRuleViolation, match="two-person rule"):
            cat.act(
                c,
                entry_id=f"{rid}@1",
                actor="alice",
                action=VerificationAction.VERIFY,
                comment=None,
            )
        # The failed action left nothing behind and the transaction is still usable.
        got = cat.get(c, f"{rid}@1")
        assert got is not None
        assert got.status == RecordStatus.UNVERIFIED


def test_db_dispute_needs_comment(engine: Engine) -> None:
    cat = DatabaseCatalog(include_fixtures=True)
    with engine.begin() as c:
        rid = add_record(c, seed_source(c))
        with pytest.raises(EvidenceRuleViolation):
            cat.act(
                c,
                entry_id=f"{rid}@1",
                actor="bob",
                action=VerificationAction.DISPUTE,
                comment=None,
            )
        e = cat.act(
            c,
            entry_id=f"{rid}@1",
            actor="bob",
            action=VerificationAction.DISPUTE,
            comment="Table 2 gives a different value",
        )
    assert e.status == RecordStatus.DISPUTED


def test_db_get_malformed_and_missing(engine: Engine) -> None:
    cat = DatabaseCatalog(include_fixtures=True)
    with engine.begin() as c:
        assert cat.get(c, "not-an-id") is None
        assert cat.get(c, f"{uuid.uuid4()}@1") is None


def test_draft_needs_two_people_when_ai_drafted_and_dosing_critical() -> None:
    e = DraftCatalog(BUNDLES).get("draft:pgx_cyp2d6:cyp2d6_star10.activity_value")
    assert e is not None
    assert (e.extraction_method, e.dosing_critical) == ("assisted", True)
    assert (e.verifiers, e.verifiers_needed) == (0, 2)


def test_db_entry_reports_verification_progress(engine: Engine) -> None:
    cat = DatabaseCatalog(include_fixtures=True)
    with engine.begin() as c:
        rid = add_record(
            c,
            seed_source(c),
            extraction_method="assisted",
            extracted_by="ai-draft",
            dosing_critical=True,
        )
        act(c, rid, "bob", "verify")
        e = cat.get(c, f"{rid}@1")
    assert e is not None
    assert (e.status, e.verifiers, e.verifiers_needed) == (RecordStatus.UNVERIFIED, 1, 2)


def test_entity_types_lists_every_type_present_most_first() -> None:
    """The Type filter is built from this, so it must not invent or omit a type.

    Covers: REQ-084
    """
    catalog = DraftCatalog(BUNDLES)
    types = catalog.entity_types()
    names = [t.entity_type for t in types]
    assert names, "the draft bundles hold records, so they hold types"
    assert len(names) == len(set(names)), "one row per type"
    # Every type a record has is offered, and nothing else.
    present = {e.entity_type for e in catalog.search(CatalogQuery(limit=500)).items}
    assert set(names) <= present
    assert [t.count for t in types] == sorted((t.count for t in types), reverse=True)
    assert sum(t.count for t in types) == catalog.search(CatalogQuery(limit=1)).total
