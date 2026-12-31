# Hosting the review demo

The demo is the whole app in one container: the built web app and the API, served from one
origin. It holds made-up and draft data only, every result is confidence grade D, and every
screen carries the research-use banner. It is never a clinical deployment (REQ-094).

## Why it is not a static site

Each simulation is at least 1,000 Monte Carlo runs of a differential-equation model
(SPEC §9), solved with SciPy across four forked worker processes. Measured in this container:

| Workers | Time for one simulation |
| --- | --- |
| 4 | 4.61 s |
| 2 | 10.75 s |
| 1 | 18.42 s |

So the maths needs real CPU, and a host that gives it four cores. Cloudflare Pages and Workers
cannot run it: no SciPy, no `fork`, and a CPU limit per request measured in milliseconds. A
custom domain on Cloudflare can still point at the service, which is the part that gives a
short, memorable link.

## Where it runs: Google Cloud Run

Chosen because it bills only while it is handling a request and scales to zero between them,
which fits a demo that is idle most of the day and then needs four cores for five seconds.

Set it up once:

```
bash deploy/cloudrun/setup.sh <your-google-cloud-project-id>
```

That script enables the services, makes the image registry and the deploy account, and sets up
Workload Identity Federation so GitHub signs in with a short-lived token for this repository
only. **No key is stored in GitHub.** It then prints five `gh variable set` commands; run
those, and every push to the working branch that passes CI redeploys the demo. The workflow
prints the URL in its run summary.

### What it costs

Nothing, at this usage, inside Google's free allowance: 180,000 vCPU-seconds, 360,000
GiB-seconds and 2 million requests a month. One simulation at four cores for five seconds is
about 20 vCPU-seconds, so the allowance covers roughly 9,000 simulations a month, and an idle
service costs nothing at all because `--min-instances 0` means nothing is running.

A card is still required on the Google Cloud account. Two guards are set in
`.github/workflows/deploy-cloudrun.yml` so a mistake cannot become a bill:

- `--max-instances 2`, so traffic cannot scale the service up without limit;
- `--min-instances 0`, so an idle demo runs nothing.

Set a budget alert as well, at the project level, in Billing → Budgets and alerts. A budget
alert does not stop spending; it emails. To hard-stop, set `--max-instances 0`, which takes the
service offline.

### The first load after an idle spell is slow

Because nothing runs while the demo is idle, the first visitor after a quiet spell waits for
the container to start: the image carries SciPy, NumPy and the built web app. `--cpu-boost`
gives it extra CPU while starting, at no charge, but the wait is still there. The alternative,
`--min-instances 1`, keeps a four-core instance running every second of the month, which is far
outside the free allowance, so the slow first load is the price of the demo being free. Later
loads are immediate until it goes idle again.

### Who can reach it

`--allow-unauthenticated`: anyone with the URL. The URL is not advertised or indexed. This is
sound only because the demo holds no real data and says so on every screen; it must not be
relaxed into a clinical or patient-data deployment. Real health data goes only into the local
copy (`./demo.sh`), which never leaves the machine it runs on (SPEC §12).

## Running it locally instead

```
git pull && ./demo.sh
```

That builds nothing in the cloud and sends nothing anywhere. It is the only way to run the app
against real data.

## The old Hugging Face Space (retired)

The demo ran on a private Hugging Face Space built from `deploy/space/`. It needed the Docker
SDK, and a private Docker-SDK Space needs a paid account; the subscription has been cancelled
(M-63). The `publish-space-legacy` job in CI still pushes there and is allowed to fail, so the
existing link does not go stale while Cloud Run is being set up. Delete that job, and
`deploy/space/`, once the Cloud Run URL is confirmed.
