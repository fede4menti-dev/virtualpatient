#!/usr/bin/env bash
# One-time Google Cloud setup so GitHub Actions can publish the demo to Cloud Run.
#
# You run this ONCE, on your own machine, signed in as yourself. It creates nothing that costs
# money while the service is idle: Cloud Run scales to zero and bills only while it is handling
# a request. It sets up Workload Identity Federation, so GitHub authenticates with a
# short-lived token and there is NO long-lived key to leak. Nothing secret is printed, and
# nothing secret needs pasting into GitHub.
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
POOL="github"
PROVIDER="github"

say() { printf '\n== %s\n' "$1"; }
have() { gcloud "$@" >/dev/null 2>&1; }

gcloud config set project "$PROJECT" >/dev/null
NUMBER="$(gcloud projects describe "$PROJECT" --format='value(projectNumber)')"
SA_EMAIL="${SA}@${PROJECT}.iam.gserviceaccount.com"

say "Turning on the services this needs"
gcloud services enable \
  run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com \
  iamcredentials.googleapis.com sts.googleapis.com

say "Making the container registry (region $REGION)"
have artifacts repositories describe "$AR_REPO" --location="$REGION" ||
  gcloud artifacts repositories create "$AR_REPO" --repository-format=docker \
    --location="$REGION" --description="VirtualPatient hosted demo images"

say "Making the deploy account"
have iam service-accounts describe "$SA_EMAIL" ||
  gcloud iam service-accounts create "$SA" --display-name="VirtualPatient GitHub deploys"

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

say "Done. Now tell GitHub where to deploy (none of this is secret):"
cat <<NEXT

  gh variable set GCP_PROJECT --body '${PROJECT}'
  gh variable set GCP_REGION --body '${REGION}'
  gh variable set GCP_SERVICE --body '${SERVICE}'
  gh variable set GCP_WORKLOAD_IDENTITY_PROVIDER --body '${PROVIDER_PATH}'
  gh variable set GCP_DEPLOY_ACCOUNT --body '${SA_EMAIL}'

Then push to the working branch. When CI passes, the demo redeploys and the workflow prints
its URL. To see the URL at any time:

  gcloud run services describe ${SERVICE} --region ${REGION} --format='value(status.url)'

NEXT
