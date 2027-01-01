# Setting up the hosted demo: instructions for whoever does it

Give this page to the person doing the Google Cloud side. It is self-contained: they do not
need to know anything about the app.

**What this achieves.** A permanent `https://…run.app` link that serves the VirtualPatient
demo, and redeploys itself whenever code that passes every check is pushed. Nothing runs, and
almost nothing is billed, while nobody is using it.

**Time:** about 30 minutes, most of it waiting for Google to enable services.

**Cost:** a few pence a month at review usage, but a payment card is required and the card can
be charged if the guards in step 6 are skipped. Do not skip step 6.

---

## Who does what

The work splits across two accounts, and one person usually does not hold both.

| Step | Where | Who needs what |
| --- | --- | --- |
| 1 to 5 | Google Cloud | The delegate. Needs to create a project and be **Owner** on it. |
| 6 | Google Cloud billing | Whoever owns the billing account. Often the same person. |
| 7 | GitHub | **The repository owner** (`fede4menti-dev/virtualpatient`). Needs admin on it. |

Step 5 prints six values. **None of them is secret** — no key, no token, no password — so the
delegate can simply send them to the repository owner by any normal means, and the owner does
step 7. This is the whole point of the setup: GitHub signs in with a short-lived token it mints
per run, so there is nothing to leak.

---

## 1. Make the project

In a browser, signed in to the Google account that will own this:

1. Go to <https://console.cloud.google.com/projectcreate>.
2. Name it something like `virtualpatient-demo`.
3. **Write down the project ID**, which is not the name: it is shown under the name box and
   usually looks like `virtualpatient-demo-482913`. Every command below needs the ID.

## 2. Turn on billing

1. Go to **Billing** in the console menu.
2. Link a billing account to the project, creating one if needed. A card is required even
   though this stays close to free.

Nothing below works before billing is linked.

## 3. Install the command-line tool

Install the Google Cloud CLI: <https://cloud.google.com/sdk/docs/install>. Then:

```bash
gcloud auth login
```

Check it landed in the right place:

```bash
gcloud auth list
```

## 4. Get the code

```bash
git clone https://github.com/fede4menti-dev/virtualpatient.git
cd virtualpatient
git checkout claude/phase0-foundations
```

## 5. Run the setup script

```bash
bash deploy/cloudrun/setup.sh <the-project-id-from-step-1>
```

It enables the services, creates the image registry, creates two service accounts (one that
deploys, one that builds), grants each exactly the rights it needs, bounds how many old images
are kept, and sets up Workload Identity Federation so GitHub can sign in as the deploy account
for this one repository and no other.

Re-running it is safe. Every step checks whether the thing already exists.

Two things worth knowing. It points your `gcloud` at this project and leaves it pointed there,
so set it back afterwards if you work on others. And the last step, which bounds how many old
images are kept, is applied by a background job rather than at once: nothing is deleted for
about a day. That step is also the only one allowed to fail without stopping the script, because
the deploy works without it.

It finishes by printing six `gh variable set` commands. **Copy that whole block** and send it to
the repository owner for step 7.

### If step 5 fails

The script stops at the first error rather than carrying on. Common causes, in the order they
bite:

| What you see | What it means | Fix |
| --- | --- | --- |
| `PERMISSION_DENIED` on `services enable` | Billing is not linked, or you are not Owner | Finish step 2; check your role under IAM |
| `NOT_FOUND` naming the project | The project *name* was used instead of the ID | Re-run with the ID from step 1 |
| `Cannot add policy binding` | The IAM APIs were still enabling | Wait a minute and re-run |
| Anything mentioning a quota or an organization policy | The project sits inside a managed organization with restrictions | Ask whoever administers that organization; a personal project avoids this |

## 6. Cap the spending. Do not skip this.

Two guards are already in the deploy: the service scales to zero when idle, and it will never
run more than two instances at once. **Neither is a spending limit.** Two instances held busy
continuously would cost around $740 a month.

Set a real cap:

1. Go to **Billing → Budgets and alerts → Create budget**.
2. Scope it to this project.
3. Set an amount you are comfortable with. £5 a month is generous for review usage.
4. Turn on **the spend cap option**, not only the email alerts. Cloud Run is one of the
   services a spend cap can pause, so usage actually stops. A plain budget alert only sends
   email and stops nothing.

Two things a spend cap does not do: requests already running finish, and stored images keep
accruing their small charge.

To take the demo offline immediately, at any time:

```bash
gcloud run services delete virtualpatient --region europe-west2
```

Do **not** use `--max-instances 0` for this. It reads like "allow zero instances" and means the
opposite: it removes the limit and reverts to Google's default of 100.

## 7. Point GitHub at the project (repository owner)

Run the six commands step 5 printed. They look like this, with real values filled in:

```bash
gh variable set GCP_PROJECT --body '<project-id>'
gh variable set GCP_REGION --body 'europe-west2'
gh variable set GCP_SERVICE --body 'virtualpatient'
gh variable set GCP_WORKLOAD_IDENTITY_PROVIDER --body 'projects/<number>/locations/global/workloadIdentityPools/github/providers/github'
gh variable set GCP_DEPLOY_ACCOUNT --body 'virtualpatient-deploy@<project-id>.iam.gserviceaccount.com'
gh variable set GCP_BUILD_ACCOUNT --body 'virtualpatient-build@<project-id>.iam.gserviceaccount.com'
```

Without the `gh` CLI, set the same six by hand: repository **Settings → Secrets and variables →
Actions → Variables → New repository variable**. They are variables, not secrets. Either way
this needs **admin** on the repository; write access is not enough.

## 8. Deploy

Push any commit to `claude/phase0-foundations`, or re-run the latest workflow from the Actions
tab. When every check passes, the demo publishes and **the run summary prints the URL**.

To fetch the URL at any time:

```bash
gcloud run services describe virtualpatient --region europe-west2 --format='value(status.url)'
```

Until the six variables are set, the deploy step skips itself and says so. It does not fail.

## 9. Check it

Open the URL. Expect:

- the first load after an idle spell to take **20 to 40 seconds** — the container is starting
  and it carries SciPy and NumPy. Later loads are immediate.
- a banner on every screen reading "Research use only. Not validated for clinical use."
- the Simulate page to answer in about five seconds.

If the first load times out rather than being slow, check the Cloud Run logs in the console:
**Cloud Run → virtualpatient → Logs**.

---

## What has not been tested

Everything above was written by reading Google's current documentation, not by running it:
there is no Google Cloud account on the machine this was prepared on, so no part of the setup
script has ever been executed against a real project. The script is syntactically valid and
every command and role was checked against Google's documentation in January 2027. Expect one
or two surprises anyway, and read the failure table in step 5 before assuming the script is
wrong.

## Region

`europe-west2` is London, chosen so the service sits in the UK. It is one of Google's **Tier 2**
regions, which are billed at a higher rate, and the free allowance is calculated at Tier 1
prices — so London buys noticeably less free usage than a Tier 1 region does.

If cost headroom matters more than UK hosting, change `REGION` in `deploy/cloudrun/setup.sh` to
`europe-west1` (Belgium) or `europe-west4` (Netherlands) before step 5, and set `GCP_REGION` to
match in step 7. Both are Tier 1 and low-CO2, and a UK visitor would not notice the difference.
