#!/usr/bin/env bash
# One-time Google Cloud setup so GitHub Actions can publish the demo to Cloud Run.
#
# You run this ONCE, on your own machine, signed in as yourself. It sets up Workload Identity
# Federation, so GitHub authenticates with a short-lived token and there is NO long-lived key
# to leak. Nothing secret is printed, and nothing secret needs pasting into GitHub.
#
# It creates nothing that bills on its own. Cloud Run scales to zero and bills only while it is
# handling a request, and the image repository this makes is empty. Storage does start billing
# once the first image is pushed, because the free Artifact Registry allowance is 0.5 GiB-month
# per billing account and this image is larger than that: see docs/HOSTING.md, which says what
# the whole thing costs and how to cap it.
#
#   bash deploy/cloudrun/setup.sh <your-google-cloud-project-id>
#
# Before running it, once, in the browser:
#   1. Make a project at https://console.cloud.google.com/projectcreate and note its ID.
#   2. Turn on billing for it. A card is required even though this stays inside the free
#      allowance; see docs/HOSTING.md for what the allowance covers and the spend cap to set.
#   3. Install the gcloud CLI and run: gcloud auth login
#
# Re-running it is safe: every step is skipped if it already exists.
set -euo pipefail

PROJECT="${1:?usage: setup.sh <google-cloud-project-id>}"
REPO="fede4menti-dev/virtualpatient"
REGION="europe-west2"          # London: closest to the UK, which Q2 put first
SERVICE="virtualpatient"
AR_REPO="virtualpatient"
SA="virtualpatient-deploy"
BUILD_SA="virtualpatient-build"
POOL="github"
PROVIDER="github"

say() { printf '\n== %s\n' "$1"; }
have() { gcloud "$@" >/dev/null 2>&1; }

# This points your gcloud at this project for everything below, and leaves it pointed there
# afterwards. If you work on other projects, set it back when you are done:
#   gcloud config set project <whatever it was>
gcloud config set project "$PROJECT" >/dev/null
NUMBER="$(gcloud projects describe "$PROJECT" --format='value(projectNumber)')"
SA_EMAIL="${SA}@${PROJECT}.iam.gserviceaccount.com"
BUILD_EMAIL="${BUILD_SA}@${PROJECT}.iam.gserviceaccount.com"

say "Turning on the services this needs"
# iam and cloudresourcemanager are not optional: without them the service-account and
# workload-identity steps below fail on a project that has never used them. compute is here
# because Cloud Run falls back to the Compute Engine default service account when no runtime
# identity is given, and that account only exists once something has pulled Compute Engine in.
gcloud services enable \
  run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com \
  iamcredentials.googleapis.com sts.googleapis.com \
  iam.googleapis.com cloudresourcemanager.googleapis.com compute.googleapis.com

say "Making the container registry (region $REGION)"
have artifacts repositories describe "$AR_REPO" --location="$REGION" ||
  gcloud artifacts repositories create "$AR_REPO" --repository-format=docker \
    --location="$REGION" --description="VirtualPatient hosted demo images"

say "Making the deploy account"
have iam service-accounts describe "$SA_EMAIL" ||
  gcloud iam service-accounts create "$SA" --display-name="VirtualPatient GitHub deploys"

# The build runs as its OWN account, named here rather than left to the default.
#
# Cloud Build's default is the Compute Engine default service account, and in an organization
# created after 3 May 2024 that account is granted nothing automatically, so the build fails on
# reading its source, writing its logs, or pushing the image. Which of those happens depends on
# an organization policy this script does not set and cannot see. Naming the account and
# granting it the three rights Google documents for a user-managed build account takes the
# organization policy out of the question entirely.
say "Making the build account"
have iam service-accounts describe "$BUILD_EMAIL" ||
  gcloud iam service-accounts create "$BUILD_SA" --display-name="VirtualPatient Cloud Build"

say "Giving the build account exactly what a build needs"
# logWriter: write the build log (the build config sets logging to CLOUD_LOGGING_ONLY, which a
#   user-managed account must use, since it may not write to a Google-owned log bucket).
# objectViewer: read the source tarball that `gcloud builds submit` uploaded.
# artifactregistry.writer: push the finished image, which happens as THIS account and not as
#   the account that submitted the build.
for ROLE in roles/logging.logWriter roles/storage.objectViewer roles/artifactregistry.writer; do
  gcloud projects add-iam-policy-binding "$PROJECT" \
    --member="serviceAccount:${BUILD_EMAIL}" --role="$ROLE" --condition=None >/dev/null
done

say "Giving it exactly the rights a deploy needs"
for ROLE in roles/run.admin roles/artifactregistry.writer roles/cloudbuild.builds.editor \
            roles/storage.admin roles/iam.serviceAccountUser; do
  gcloud projects add-iam-policy-binding "$PROJECT" \
    --member="serviceAccount:${SA_EMAIL}" --role="$ROLE" --condition=None >/dev/null
done

say "Letting GitHub sign in as that account, for this repository only"
have iam workload-identity-pools describe "$POOL" --location=global ||
  gcloud iam workload-identity-pools create "$POOL" --location=global \
    --display-name="GitHub Actions"
have iam workload-identity-pools providers describe "$PROVIDER" \
    --location=global --workload-identity-pool="$POOL" ||
  gcloud iam workload-identity-pools providers create-oidc "$PROVIDER" \
    --location=global --workload-identity-pool="$POOL" \
    --display-name="GitHub" \
    --issuer-uri="https://token.actions.githubusercontent.com" \
    --attribute-mapping="google.subject=assertion.sub,attribute.repository=assertion.repository" \
    --attribute-condition="assertion.repository=='${REPO}'"

gcloud iam service-accounts add-iam-policy-binding "$SA_EMAIL" \
  --role=roles/iam.workloadIdentityUser \
  --member="principalSet://iam.googleapis.com/projects/${NUMBER}/locations/global/workloadIdentityPools/${POOL}/attribute.repository/${REPO}" \
  >/dev/null

PROVIDER_PATH="projects/${NUMBER}/locations/global/workloadIdentityPools/${POOL}/providers/${PROVIDER}"

# Every push tags a new image with its commit, so without this the repository grows for ever
# and storage is the one charge that does not scale to zero. Shared layers are stored once, so
# the growth is the app layer rather than the whole image, but it is still growth.
say "Keeping only the last few images (not required: the deploy works without it)"
CLEANUP="$(mktemp)"
trap 'rm -f "$CLEANUP"' EXIT
cat > "$CLEANUP" <<'POLICY'
[
  {
    "name": "keep-the-last-five",
    "action": {"type": "Keep"},
    "mostRecentVersions": {"keepCount": 5}
  },
  {
    "name": "delete-the-rest-after-a-week",
    "action": {"type": "Delete"},
    "condition": {"olderThan": "7d"}
  }
]
POLICY
if gcloud artifacts repositories set-cleanup-policies "$AR_REPO" --location="$REGION" \
     --policy="$CLEANUP" --no-dry-run; then
  KEPT="set: the last 5 images are kept, anything older than 7 days is deleted. A background
    job applies it, so nothing is deleted on the spot; allow about a day."
else
  # Not fatal. This bounds a small storage charge; everything else above is what makes the
  # deploy work, and it has already succeeded by the time we get here.
  KEPT="NOT set: run the command above by hand, or set a cleanup policy in the console at
    Artifact Registry > virtualpatient > Cleanup policies. Without one the repository grows."
fi

say "Done. Now tell GitHub where to deploy (none of this is secret):"
cat <<NEXT

  gh variable set GCP_PROJECT --body '${PROJECT}'
  gh variable set GCP_REGION --body '${REGION}'
  gh variable set GCP_SERVICE --body '${SERVICE}'
  gh variable set GCP_WORKLOAD_IDENTITY_PROVIDER --body '${PROVIDER_PATH}'
  gh variable set GCP_DEPLOY_ACCOUNT --body '${SA_EMAIL}'
  gh variable set GCP_BUILD_ACCOUNT --body '${BUILD_EMAIL}'

Old images: ${KEPT}

Then push to claude/phase0-foundations. When CI passes, the demo redeploys and the workflow
prints its URL. To see the URL at any time:

  gcloud run services describe ${SERVICE} --region ${REGION} --format='value(status.url)'

NEXT
