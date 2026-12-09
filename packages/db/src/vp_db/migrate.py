"""Run Alembic migrations programmatically."""

import os
from importlib import resources

from alembic import command
from alembic.config import Config

ENV_VAR = "VP_DATABASE_URL"


def database_url() -> str:
    """Database URL from ``VP_DATABASE_URL``. No default: a missing DB is a configuration error."""
    url = os.environ.get(ENV_VAR)
    if not url:
        raise RuntimeError(f"{ENV_VAR} is not set")
    return url


def _config(url: str) -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", str(resources.files("vp_db").joinpath("migrations")))
    cfg.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    return cfg


def upgrade_to_head(url: str | None = None) -> None:
    command.upgrade(_config(url or database_url()), "head")


def downgrade_to_base(url: str | None = None) -> None:
    command.downgrade(_config(url or database_url()), "base")
