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

Set it up once. **docs/CLOUD_RUN_SETUP.md is the step-by-step version**, written to be handed
to whoever does it; this section is the summary.

```
bash deploy/cloudrun/setup.sh <your-google-cloud-project-id>
```

That script enables the services, makes the image registry, the deploy account and the build
account, bounds how many images are kept, and sets up
Workload Identity Federation so GitHub signs in with a short-lived token for this repository
only. **No key is stored in GitHub.** It then prints six `gh variable set` commands; run
those, and every push to the working branch that passes CI redeploys the demo. The workflow
prints the URL in its run summary.

### What it costs

Close to nothing at this usage, but not nothing, and the figures below are the ones that were
checked rather than the ones that sound right.

**Cloud Run.** The free allowance is 180,000 vCPU-seconds, 360,000 GiB-seconds and 2 million
requests a month, aggregated per billing account rather than per project. One simulation at
four cores for five seconds is about 20 vCPU-seconds. But the allowance is applied as a
*spending-based discount computed at Tier 1 prices*, and London (`europe-west2`) is a **Tier 2
region**, billed at a higher rate per resource-second. So the allowance buys fewer simulations
in London than the headline resource-second figures suggest: treat "thousands a month, not tens
of thousands" as the honest statement, because Google does not publish a per-tier
resource-second rate to divide by.

If cost headroom matters more than keeping the service in the UK, change `REGION` in
`deploy/cloudrun/setup.sh` to `europe-west1` (Belgium) or `europe-west4` (Netherlands): both
are Tier 1, both are low-CO2, and a UK visitor would not notice the difference. London is the
default because this is a medical app and a UK-first one (Q2), which is a reason about where
data sits, not about speed.

**Artifact Registry.** This is the charge that does not scale to zero. The free allowance is
0.5 GiB-month per billing account and the image is larger than that on its own, so storage
bills from the first deploy, at about $0.10 per GiB-month. Each commit tags a new image, but
shared layers are stored once, so later pushes add the app layer rather than another whole
image. `setup.sh` sets a cleanup policy that keeps the last five images and deletes anything
older than a week, which bounds it. If the same billing account already holds images elsewhere,
the free allowance may be spent before this repository touches it.

**Cloud Build.** 2,500 free build-minutes a month per billing account, on the default pool.
One build of this image takes a few minutes, so a busy day of pushes is still inside it.

**Egress.** Cloud Run's free egress allowance is 1 GiB a month within North America only, so
traffic to a UK reader is billed from the first gibibyte. At a handful of reviewers loading a
1 MB page this is pennies; at any real traffic it is worth looking at.

### Capping it

An idle service costs nothing to run, and `--max-instances 2` means a burst cannot scale the
service up without limit. Neither of those is a spending limit: two instances held busy
continuously would cost roughly $740 a month in London, so the rate cap bounds the shape of a
bill and not its size.

The real stop is a **spend cap budget**, in Billing → Budgets and alerts. Cloud Run is one of
the services a spend cap can pause, so usage stops for the rest of the budget period instead of
merely emailing. Set one. Two things it does not do: requests already in flight finish, and
resources that sit there (the stored images) keep accruing, so a spend cap is not the same as
the project going dark.

A plain budget *alert*, which is the default, only sends email. It stops nothing.

> Do **not** reach for `--max-instances 0` as an emergency brake. It does the opposite of what
> it looks like: 0 removes the service-level limit and reverts to the default of 100 instances.
> This document said it was a hard stop, which was wrong and would have uncapped the thing
> someone was trying to cap. To take the demo down at once, delete the service:
> `gcloud run services delete virtualpatient --region europe-west2`.

### The first load after an idle spell is slow

Because nothing runs while the demo is idle, the first visitor after a quiet spell waits for
the container to start: the image carries SciPy, NumPy and the built web app. `--cpu-boost`
doubles the CPU while it starts, which shortens that wait, and it is **billed** at the boosted
rate for the whole startup: 8 vCPU for this four-core service, not 4. It is kept because a cold
start is the worst thing a first reader meets, not because it is free.

The alternative, `--min-instances 1`, keeps a four-core instance running every second of the
month, which is far outside the free allowance. So the slow first load is the price of the demo
being nearly free. Later loads are immediate until it goes idle again.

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

## The old Hugging Face Space (gone)

The demo used to run on a private Hugging Face Space built from `deploy/space/`. A private
Docker-SDK Space needs a paid account, that subscription was cancelled, and the link stopped
working. The job that published it, the workflow it called, the `deploy/space/` build context
and the `open-on-phone.html` QR page that pointed at the old URL have all been deleted.

One thing is left for whoever owns the repository: the `HF_TOKEN` secret in **Settings →
Secrets and variables → Actions**. Nothing reads it any more. It is worth deleting, since a
token nobody uses is a token nobody notices has leaked, but it is not deleted here in case the
subscription comes back.
