"""Knowledge-base command line: ``vp-kb``. Uses ``VP_DATABASE_URL``.

    vp-kb migrate                      apply database migrations
    vp-kb import-drafts FILE...        import draft bundles as unverified records
    vp-kb setup --drafts DIR           both: migrate, then import every *.json in DIR

Imports never verify anything; see vp_evidence.importer.
"""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from sqlalchemy import create_engine

from vp_db import database_url, upgrade_to_head
from vp_evidence.drafts import load_bundle
from vp_evidence.importer import import_bundle


def _import(paths: Sequence[Path]) -> None:
    if not paths:
        raise SystemExit("no draft bundles given")
    engine = create_engine(database_url())
    try:
        with engine.begin() as c:
            for p in paths:
                s = import_bundle(c, load_bundle(p))
                print(
                    f"{s.bundle_id}: {s.inserted} new, {s.new_versions} new versions,"
                    f" {s.unchanged} unchanged (all unverified)"
                )
    finally:
        engine.dispose()


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="vp-kb", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("migrate", help="apply database migrations")
    imp = sub.add_parser("import-drafts", help="import draft bundles as unverified records")
    imp.add_argument("files", nargs="+", type=Path)
    setup = sub.add_parser("setup", help="migrate, then import every draft bundle in a folder")
    setup.add_argument("--drafts", type=Path, required=True)
    args = parser.parse_args(argv)

    if args.command in ("migrate", "setup"):
        upgrade_to_head()
        print("database migrated")
    if args.command == "import-drafts":
        _import(args.files)
    if args.command == "setup":
        _import(sorted(args.drafts.glob("*.json")))
    sys.stdout.flush()
