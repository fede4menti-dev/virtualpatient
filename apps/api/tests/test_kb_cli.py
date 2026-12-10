"""vp-kb command line against a real database.

Covers: REQ-024
"""

from pathlib import Path

import pytest
from sqlalchemy import create_engine, text

from vp_api.kb_cli import main

REPO = Path(__file__).resolve().parents[3]


def test_setup_migrates_and_imports_then_is_idempotent(
    db_url: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("VP_DATABASE_URL", db_url)
    main(["setup", "--drafts", str(REPO / "kb" / "drafts")])
    first = capsys.readouterr().out
    assert "database migrated" in first
    assert "pgx_cyp2d6: 11 new" in first
    main(["setup", "--drafts", str(REPO / "kb" / "drafts")])
    assert "pgx_cyp2d6: 0 new, 0 new versions, 11 unchanged" in capsys.readouterr().out
    eng = create_engine(db_url)
    with eng.connect() as c:
        statuses = (
            c.execute(text("SELECT DISTINCT status::text FROM evidence.record_status"))
            .scalars()
            .all()
        )
    eng.dispose()
    assert statuses == ["unverified"]


def test_import_needs_files() -> None:
    with pytest.raises(SystemExit):
        main(["import-drafts"])
