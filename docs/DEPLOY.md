# Deploying redpen to Google Cloud

Copy-paste guide. Every command is meant to run as written once the variables in
step 0 are set. Written so a person or a coding agent can follow it top to bottom.

Cost guardrails used throughout: Cloud Run scales to zero, at most **1 instance**,
a **budget alert**, and a single teardown section at the end.

---

## 0. Variables

```bash
export PROJECT_ID="your-gcp-project-id"
export REGION="asia-south1"          # Cloud Run region (Mumbai)
export MODEL_LOCATION="global"       # where your model is offered; Muse Ember is global only
export REDPEN_MODEL="vertex_maas:meta/muse-ember-1.1"   # see "Choosing the model" below
export PRICE_IN="0.00007"    # USD per 1,000 input tokens; Google lists prices per 1M, so divide by 1,000
export PRICE_OUT="0.00035"   # USD per 1,000 output tokens; these two drive the spending cap
export SERVICE="redpen"
export SA="redpen-runner@${PROJECT_ID}.iam.gserviceaccount.com"
gcloud config set project "$PROJECT_ID"
gcloud config set billing/quota_project "$PROJECT_ID"   # the budget command in step 12 needs it
```

The project needs billing linked: `gcloud billing projects link "$PROJECT_ID" --billing-account=<id>`.
If that says the Cloud Billing API is disabled, run
`gcloud services enable cloudbilling.googleapis.com` first.

### Choosing the model

`REDPEN_MODEL` is `provider:model`. Change it any time with one command (step 11), no code change.

| Kind | Example value |
|---|---|
| Meta Muse Ember 1.1 (Preview), $0.07 in / $0.35 out per 1M tokens | `vertex_maas:meta/muse-ember-1.1` |
| Gemini 3.1 Flash-Lite, $0.25 in / $1.50 out per 1M tokens | `google_vertexai:gemini-3.1-flash-lite` |

Prices are from December 2026. Check the official pages before you rely on them:
[partner models](https://cloud.google.com/model-garden/partner-models/pricing),
[Gemini](https://cloud.google.com/vertex-ai/generative-ai/pricing).

A new project gets only 6 Muse Ember requests a minute, so redpen spaces its calls 10 seconds
apart (`MUSE_PACE` in `src/redpen/llm.py`). If Google raises your quota, raise that too.

Find the exact model id on the model's Model Garden page ("Use this model" / API
sample). Enable the model there first; partner models need a one-time click to accept
their terms.

## 1. Enable the APIs

```bash
gcloud services enable run.googleapis.com aiplatform.googleapis.com \
  firestore.googleapis.com secretmanager.googleapis.com \
  artifactregistry.googleapis.com cloudbuild.googleapis.com compute.googleapis.com \
  billingbudgets.googleapis.com cloudbilling.googleapis.com \
  cloudresourcemanager.googleapis.com iam.googleapis.com
```

Do step 12 (the budget alert) now, before anything can cost money.

## 2. Firestore (allowlist, pause switch, spending caps, memory)

```bash
gcloud firestore databases create --location="$REGION" --type=firestore-native
```

Skip if the project already has a default Firestore database.

## 3. Service account (no keys, least privilege)

```bash
gcloud iam service-accounts create redpen-runner --display-name="redpen"
for ROLE in roles/aiplatform.user roles/datastore.user roles/secretmanager.secretAccessor; do
  gcloud projects add-iam-policy-binding "$PROJECT_ID" \
    --member="serviceAccount:${SA}" --role="$ROLE" --condition=None
done
```

## 4. Create the GitHub App

GitHub → Settings → Developer settings → GitHub Apps → **New GitHub App**.

| Field | Value |
|---|---|
| Name | `redpen-<you>` (`redpen` itself is taken: it is a GitHub user) |
| Homepage URL | your repo URL |
| Webhook URL | `https://redpen-<project-number>.<region>.run.app/webhook` (Cloud Run's fixed address; checked in step 7) |
| Webhook secret | the `redpen-webhook-secret` value; create it first with step 5 |
| Repository permissions | Contents: **Read** · Pull requests: **Read & write** · Issues: **Read & write** · Checks: **Read & write** · Metadata: **Read** |
| Subscribe to events | **Pull request**, **Issue comment**, **Pull request review comment** |
| Where can it be installed | **Only on this account** (private use) |

Find the project number with `gcloud projects describe "$PROJECT_ID" --format='value(projectNumber)'`.
Then set these for step 6, using the app name you chose:

```bash
export APP_ID="<app-id>"
export BOT_LOGIN="redpen-<you>[bot]"
export COMMAND_PREFIX="@redpen-<you>"
```

After creating it: note the **App ID**, then **Generate a private key** (downloads a `.pem`).
Then **Install App** on the repos you want reviewed.

## 5. Store the secrets

```bash
openssl rand -hex 32 | tr -d '\r\n' | gcloud secrets create redpen-webhook-secret --data-file=-
gcloud secrets create redpen-private-key --data-file=path/to/redpen.private-key.pem
openssl rand -hex 24 | tr -d '\r\n' | gcloud secrets create redpen-dashboard-token --data-file=-
```

To paste the webhook secret into GitHub without showing it, pipe
`gcloud secrets versions access latest --secret redpen-webhook-secret` into `pbcopy` (macOS)
or `Set-Clipboard` (PowerShell).

Delete the downloaded `.pem` afterwards. Never commit it (`.gitignore` already blocks `*.pem`).

## 6. Deploy

```bash
gcloud run deploy "$SERVICE" --source . --region "$REGION" \
  --service-account "$SA" \
  --allow-unauthenticated \
  --min-instances 0 --max-instances 1 \
  --cpu 1 --memory 1Gi --timeout 600 --concurrency 4 \
  --no-cpu-throttling \
  --set-env-vars "REDPEN_GITHUB_APP_ID=${APP_ID},REDPEN_BOT_LOGIN=${BOT_LOGIN},REDPEN_COMMAND_PREFIX=${COMMAND_PREFIX},REDPEN_GCP_PROJECT=${PROJECT_ID},REDPEN_GCP_LOCATION=${MODEL_LOCATION},REDPEN_MODEL=${REDPEN_MODEL},REDPEN_USD_PER_1K_INPUT_TOKENS=${PRICE_IN},REDPEN_USD_PER_1K_OUTPUT_TOKENS=${PRICE_OUT},REDPEN_STORE_BACKEND=firestore" \
  --set-secrets "REDPEN_GITHUB_WEBHOOK_SECRET=redpen-webhook-secret:latest,REDPEN_GITHUB_PRIVATE_KEY=redpen-private-key:latest,REDPEN_DASHBOARD_TOKEN=redpen-dashboard-token:latest"
```

Why these flags:
- `--allow-unauthenticated`: GitHub must reach the webhook. Every request is still checked
  against the webhook secret, and unsigned ones get a 401.
- `--min-instances 0 --max-instances 1`: nothing runs (or bills) when idle, and a flood of
  webhooks can never fan out into many instances.
- `--no-cpu-throttling`: the review runs after redpen answers GitHub (GitHub waits only 10
  seconds). Without this flag Cloud Run would freeze the review halfway. It bills while
  the instance is alive, and the instance shuts down after a few idle minutes.

## 7. Point GitHub at the service

```bash
URL=$(gcloud run services describe "$SERVICE" --region "$REGION" --format='value(status.url)')
echo "$URL"
gcloud run services update "$SERVICE" --region "$REGION" --update-env-vars "REDPEN_PUBLIC_URL=${URL}"
```

In the GitHub App settings check that **Webhook URL** is `${URL}/webhook`. `gcloud` may show a second
address ending in `.a.run.app`; both reach the same service.

If you put a custom domain in front, use it as `REDPEN_PUBLIC_URL`. The webhook can stay on
the Cloud Run address.

### Home page (optional)

`site/` is a static home page for the custom domain, made for Vercel. It answers `/`, and
`site/vercel.json` passes every other address on to Cloud Run, so visitors never wake redpen up.
Put your own Cloud Run address in that file and the demo film at `site/home/demo.mp4` (it is not in
git), then run `npx vercel deploy --prod` inside `site/`. A push to `main` does not publish it.

### Sign in with GitHub (optional)

Until you do this, the dashboard asks for the `redpen-dashboard-token` password.

1. In the GitHub App settings, set **Callback URL** to `<public URL>/login/github/done`.
2. **Generate a new client secret** there, and store it:

```bash
gcloud secrets create redpen-github-client-secret --data-file=-   # paste it, then Ctrl+D twice
gcloud run services update "$SERVICE" --region "$REGION" \
  --update-env-vars "^;^REDPEN_GITHUB_CLIENT_ID=<client id>;REDPEN_DASHBOARD_USERS=<you>,<friend>" \
  --update-secrets "REDPEN_GITHUB_CLIENT_SECRET=redpen-github-client-secret:latest"
```

Everyone in `REDPEN_DASHBOARD_USERS` can see and change everything. If one of them renames
their GitHub account, update the list, because someone else could take the old name.

Once GitHub sign-in works, you can turn the password off:

```bash
gcloud run services update "$SERVICE" --region "$REGION" --remove-secrets REDPEN_DASHBOARD_TOKEN
```

## 8. Proof sandbox (where redpen runs its bug-proving tests)

PR code is untrusted, so proof tests run in a second Cloud Run service built from the
same image, with **no secrets**, a service account with **no roles**, and **no internet**
(all egress goes into a VPC that has no NAT). Only redpen's own service account may call it.

```bash
# A service account with no roles at all
gcloud iam service-accounts create redpen-sandbox --display-name="redpen sandbox (no permissions)"

# A network with no route to the internet
gcloud compute networks create redpen-sandbox-net --subnet-mode=custom
gcloud compute networks subnets create redpen-sandbox-subnet \
  --network=redpen-sandbox-net --region="$REGION" --range=10.8.0.0/26

# Same image as the main service
IMAGE=$(gcloud run services describe "$SERVICE" --region "$REGION" \
  --format='value(spec.template.spec.containers[0].image)')
gcloud run deploy redpen-sandbox --image "$IMAGE" --region "$REGION" \
  --service-account "redpen-sandbox@${PROJECT_ID}.iam.gserviceaccount.com" \
  --no-allow-unauthenticated \
  --network redpen-sandbox-net --subnet redpen-sandbox-subnet --vpc-egress all-traffic \
  --min-instances 0 --max-instances 2 --concurrency 1 \
  --cpu 1 --memory 1Gi --timeout 120 \
  --set-env-vars "REDPEN_APP=redpen.sandbox.server:app"

# Let only redpen call it, then tell redpen where it is
gcloud run services add-iam-policy-binding redpen-sandbox --region "$REGION" \
  --member "serviceAccount:${SA}" --role roles/run.invoker
SANDBOX_URL=$(gcloud run services describe redpen-sandbox --region "$REGION" --format='value(status.url)')
gcloud run services update "$SERVICE" --region "$REGION" --update-env-vars "REDPEN_SANDBOX_URL=${SANDBOX_URL}"
```

Without `REDPEN_SANDBOX_URL` redpen still reviews; it just cannot prove findings.
After each main redeploy, give the sandbox the new image too (step 11).

Check that it is locked down:

```bash
curl -s -o /dev/null -w '%{http_code}\n' -X POST "$SANDBOX_URL/run" -d '{}'   # 403: callers need redpen's identity
```

## 9. Turn reviews on (allowlist and caps)

redpen denies everyone until an owner is on the allowlist. Run from your machine:

```bash
gcloud auth application-default login
export REDPEN_STORE_BACKEND=firestore REDPEN_GCP_PROJECT="$PROJECT_ID"
uv run redpen-admin allow <your-github-username>
uv run redpen-admin cap default 1.00         # USD per owner per month (about ₹93)
uv run redpen-admin status
```

You can also do all of this, and switch the model, on `/dashboard`.

Other commands: `allow <friend>`, `disallow <owner>`, `cap <owner> <usd>`,
`pause` (stops every review at once), `resume`.

## 10. Check it works

Dashboard: open `${URL}/dashboard` and sign in with GitHub, or with the password from
`gcloud secrets versions access latest --secret redpen-dashboard-token`.

```bash
curl -s -o /dev/null -w '%{http_code}\n' "$URL/dashboard"   # 303 (to the sign-in page)
curl -s -o /dev/null -w '%{http_code}\n' -X POST "$URL/webhook" -d '{}'   # 401 (unsigned)
```

`/healthz` answers 404 on Cloud Run: Google reserves that path and the request never reaches redpen.

Then open a small PR in an installed repo. Within a minute or two a review appears.
GitHub App settings → **Advanced** → Recent deliveries shows each webhook and its response.
Logs:

```bash
gcloud run services logs read "$SERVICE" --region "$REGION" --limit 50
```

## 11. Day-to-day

To switch between Muse Ember and Gemini, use Settings on the dashboard: it knows their prices.
A model picked there wins over the command below, which is for any other model.

```bash
# Switch model (always change the prices with it, or the spending cap will be wrong)
gcloud run services update "$SERVICE" --region "$REGION" --update-env-vars \
  "REDPEN_MODEL=google_vertexai:gemini-3.1-flash-lite,REDPEN_USD_PER_1K_INPUT_TOKENS=0.00025,REDPEN_USD_PER_1K_OUTPUT_TOKENS=0.0015"

# Redeploy both services after code changes
gcloud run deploy "$SERVICE" --source . --region "$REGION"
IMAGE=$(gcloud run services describe "$SERVICE" --region "$REGION" \
  --format='value(spec.template.spec.containers[0].image)')
gcloud run services update redpen-sandbox --image "$IMAGE" --region "$REGION"
```

## 12. Budget alert (do this once)

```bash
BILLING=$(gcloud billing projects describe "$PROJECT_ID" --format='value(billingAccountName)' | sed 's|billingAccounts/||')
gcloud billing budgets create --billing-account="$BILLING" \
  --display-name="redpen" --budget-amount=100INR \
  --filter-projects="projects/${PROJECT_ID}" \
  --threshold-rule=percent=0.5 --threshold-rule=percent=0.9 --threshold-rule=percent=1.0
```

The currency must match your billing account's currency. A budget **alerts**, it does not
stop spending. redpen's own spending cap (in Firestore) is what stops reviews.

## 13. Teardown (stop all billing)

```bash
gcloud iam workload-identity-pools delete redpen-github --location=global --quiet
gcloud iam service-accounts delete "redpen-deployer@${PROJECT_ID}.iam.gserviceaccount.com" --quiet
gcloud run services delete "$SERVICE" --region "$REGION" --quiet
gcloud run services delete redpen-sandbox --region "$REGION" --quiet
gcloud compute networks subnets delete redpen-sandbox-subnet --region "$REGION" --quiet
gcloud compute networks delete redpen-sandbox-net --quiet
for S in redpen-webhook-secret redpen-private-key redpen-dashboard-token redpen-github-client-secret; do
  gcloud secrets delete "$S" --quiet
done
gcloud artifacts repositories delete cloud-run-source-deploy --location "$REGION" --quiet
gcloud storage rm --recursive "gs://run-sources-${PROJECT_ID}-${REGION}"
for ROLE in roles/aiplatform.user roles/datastore.user roles/secretmanager.secretAccessor; do
  gcloud projects remove-iam-policy-binding "$PROJECT_ID" \
    --member="serviceAccount:${SA}" --role="$ROLE" --condition=None
done
gcloud iam service-accounts delete "$SA" --quiet
gcloud iam service-accounts delete "redpen-sandbox@${PROJECT_ID}.iam.gserviceaccount.com" --quiet
```

If the subnet refuses to delete, wait: Cloud Run can hold its addresses for an hour or two.
If the project is shared with other apps, check that `cloud-run-source-deploy` and the
`run-sources` bucket hold only redpen's files before deleting them.

Firestore's free tier covers redpen's small usage. If the project holds nothing but redpen, you can
remove everything by deleting it: `gcloud projects delete "$PROJECT_ID"`. Also uninstall or delete the GitHub App.

## 14. Deploy on every push to main (optional)

`.github/workflows/ci.yml` runs the tests, builds one image and deploys both services. GitHub
signs in with short-lived tokens, so no Google key is stored. Only the `main` branch of your
repo can use it, and it can change only redpen's two services. Do this after steps 6 and 8.

```bash
export REPO="<you>/redpen"
export REPO_ID=$(gh api "repos/$REPO" -q .id)
export DEPLOYER="redpen-deployer@${PROJECT_ID}.iam.gserviceaccount.com"
export POOL="projects/$(gcloud projects describe "$PROJECT_ID" --format='value(projectNumber)')/locations/global/workloadIdentityPools/redpen-github"

gcloud services enable iamcredentials.googleapis.com sts.googleapis.com
gcloud iam service-accounts create redpen-deployer --display-name="redpen deploys from GitHub"
gcloud iam workload-identity-pools create redpen-github --location=global
gcloud iam workload-identity-pools providers create-oidc github --location=global \
  --workload-identity-pool=redpen-github \
  --issuer-uri="https://token.actions.githubusercontent.com" \
  --attribute-mapping="google.subject=assertion.sub,attribute.repository_id=assertion.repository_id" \
  --attribute-condition="assertion.repository_id == '${REPO_ID}' && assertion.ref == 'refs/heads/main'"

gcloud iam service-accounts add-iam-policy-binding "$DEPLOYER" \
  --role=roles/iam.workloadIdentityUser \
  --member="principalSet://iam.googleapis.com/${POOL}/attribute.repository_id/${REPO_ID}"
for S in redpen redpen-sandbox; do
  gcloud run services add-iam-policy-binding "$S" --region "$REGION" \
    --member="serviceAccount:${DEPLOYER}" --role=roles/run.developer
done
for A in redpen-runner redpen-sandbox; do
  gcloud iam service-accounts add-iam-policy-binding "$A@${PROJECT_ID}.iam.gserviceaccount.com" \
    --member="serviceAccount:${DEPLOYER}" --role=roles/iam.serviceAccountUser
done
gcloud artifacts repositories add-iam-policy-binding cloud-run-source-deploy --location "$REGION" \
  --member="serviceAccount:${DEPLOYER}" --role=roles/artifactregistry.writer

gh variable set GCP_PROJECT -R "$REPO" -b "$PROJECT_ID"
gh variable set GCP_REGION -R "$REPO" -b "$REGION"
gh variable set GCP_DEPLOYER -R "$REPO" -b "$DEPLOYER"
gh variable set GCP_WIF_PROVIDER -R "$REPO" -b "${POOL}/providers/github"
```

Each deploy stores another image, so keep only the newest three:

```bash
echo '[{"name":"keep-3","action":{"type":"Keep"},"mostRecentVersions":{"keepCount":3}},
{"name":"delete-old","action":{"type":"Delete"},"condition":{"tagState":"any","olderThan":"1d"}}]' > cleanup.json
gcloud artifacts repositories set-cleanup-policies cloud-run-source-deploy \
  --location "$REGION" --policy=cleanup.json --no-dry-run
```

The pipeline changes only the code. Change settings and secrets with the commands above.
