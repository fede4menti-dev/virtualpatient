"""Local demo server: `uv run vp-api-demo`. Demo endpoints only, bound to this computer.

Login is not set up in the demo (OIDC values are placeholders that reject every token), so
only /health and /api/v1/demo/* work. Never use this entry point in a deployment.
"""

import uvicorn

from vp_api.app import create_app
from vp_api.settings import Settings

LOCAL_ONLY = "127.0.0.1"
PORT = 8000  # literal-ok: matches the web dev proxy


def main() -> None:
    settings = Settings(
        oidc_issuer="demo-no-login",
        oidc_audience="demo-no-login",
        oidc_jwks_url="http://127.0.0.1:9/demo-no-login",
        demo_mode=True,
    )
    uvicorn.run(create_app(settings), host=LOCAL_ONLY, port=PORT)
