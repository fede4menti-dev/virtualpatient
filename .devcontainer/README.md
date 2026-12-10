# VirtualPatient demo in GitHub Codespaces

The app starts by itself and opens in a new browser tab. If the tab does not open:

1. Open the **Ports** tab at the bottom of this window.
2. Click the globe icon next to **VirtualPatient (demo)** (port 5173).

The link is private: only you, signed in to GitHub, can open it.

If the page says the demo server is not running, open a terminal (Terminal > New Terminal)
and run:

    bash .devcontainer/start.sh

Logs: `/tmp/vp-api.log` (backend) and `/tmp/vp-web.log` (web app).

Research use only. Demo mode: results are grade D and must not inform any treatment.
Stop the codespace when you are done (github.com/codespaces) so it does not use up your
free monthly hours.
