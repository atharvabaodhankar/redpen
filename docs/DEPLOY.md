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
export MODEL_LOCATION="us-central1"  # where your model is offered in Vertex AI; check Model Garden
export REDPEN_MODEL="vertex_maas:meta/<model-id>"   # see "Choosing the model" below
export PRICE_IN="<usd-per-1k-input-tokens>"    # from the Vertex AI pricing page for your model
export PRICE_OUT="<usd-per-1k-output-tokens>"  # these two drive the spending cap
export SERVICE="redpen"
export SA="redpen-runner@${PROJECT_ID}.iam.gserviceaccount.com"
gcloud config set project "$PROJECT_ID"
```

### Choosing the model

`REDPEN_MODEL` is `provider:model`. Change it any time with one command (step 9), no code change.

| Kind | Example value |
|---|---|
| Model Garden partner model (Meta and others), pay per token | `vertex_maas:meta/<model-id>` |
| Gemini on Vertex AI | `google_vertexai:gemini-2.5-flash` |

Find the exact model id on the model's Model Garden page ("Use this model" / API
sample). Enable the model there first; partner models need a one-time click to accept
their terms.

## 1. Enable the APIs

```bash
gcloud services enable run.googleapis.com aiplatform.googleapis.com \
  firestore.googleapis.com secretmanager.googleapis.com \
  artifactregistry.googleapis.com cloudbuild.googleapis.com
```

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
| Name | `redpen` (must be unique on GitHub; add a suffix if taken) |
| Homepage URL | your repo URL |
| Webhook URL | `https://example.com/webhook` for now; fixed in step 7 |
| Webhook secret | output of `openssl rand -hex 32` (keep it for step 5) |
| Repository permissions | Contents: **Read** · Pull requests: **Read & write** · Issues: **Read & write** · Metadata: **Read** |
| Subscribe to events | **Pull request**, **Issue comment**, **Pull request review comment** |
| Where can it be installed | **Only on this account** (private use) |

After creating it: note the **App ID**, then **Generate a private key** (downloads a `.pem`).
Then **Install App** on the repos you want reviewed.

## 5. Store the secrets

```bash
printf '%s' "<webhook-secret>" | gcloud secrets create redpen-webhook-secret --data-file=-
gcloud secrets create redpen-private-key --data-file=path/to/redpen.private-key.pem
printf '%s' "$(openssl rand -hex 24)" | gcloud secrets create redpen-dashboard-token --data-file=-
```

Delete the downloaded `.pem` afterwards. Never commit it (`.gitignore` already blocks `*.pem`).

## 6. Deploy

```bash
gcloud run deploy "$SERVICE" --source . --region "$REGION" \
  --service-account "$SA" \
  --allow-unauthenticated \
  --min-instances 0 --max-instances 1 \
  --cpu 1 --memory 1Gi --timeout 600 --concurrency 4 \
  --no-cpu-throttling \
  --set-env-vars "REDPEN_GITHUB_APP_ID=<app-id>,REDPEN_GCP_PROJECT=${PROJECT_ID},REDPEN_GCP_LOCATION=${MODEL_LOCATION},REDPEN_MODEL=${REDPEN_MODEL},REDPEN_USD_PER_1K_INPUT_TOKENS=${PRICE_IN},REDPEN_USD_PER_1K_OUTPUT_TOKENS=${PRICE_OUT},REDPEN_STORE_BACKEND=firestore" \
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

In the GitHub App settings set **Webhook URL** to `${URL}/webhook` and save.

## 8. Turn reviews on (allowlist and caps)

redpen denies everyone until an owner is on the allowlist. Run from your machine:

```bash
gcloud auth application-default login
export REDPEN_STORE_BACKEND=firestore REDPEN_GCP_PROJECT="$PROJECT_ID"
uv run redpen-admin allow <your-github-username>
uv run redpen-admin cap default 1.00         # USD per owner per month (about ₹93)
uv run redpen-admin status
```

Other commands: `allow <friend>`, `disallow <owner>`, `cap <owner> <usd>`,
`pause` (stops every review at once), `resume`.

## 9. Check it works

Dashboard: open `${URL}/dashboard`, any username, password from
`gcloud secrets versions access latest --secret redpen-dashboard-token`.


```bash
curl -s "$URL/healthz"                       # {"status":"ok",...}
curl -s -o /dev/null -w '%{http_code}\n' -X POST "$URL/webhook" -d '{}'   # 401 (unsigned)
```

Then open a small PR in an installed repo. Within a minute or two a review appears.
GitHub App settings → **Advanced** → Recent deliveries shows each webhook and its response.
Logs:

```bash
gcloud run services logs read "$SERVICE" --region "$REGION" --limit 50
```

## 10. Day-to-day

```bash
# Switch model
gcloud run services update "$SERVICE" --region "$REGION" --update-env-vars "REDPEN_MODEL=google_vertexai:gemini-2.5-flash"

# Redeploy after code changes
gcloud run deploy "$SERVICE" --source . --region "$REGION"
```

## 11. Budget alert (do this once)

```bash
BILLING=$(gcloud billing projects describe "$PROJECT_ID" --format='value(billingAccountName)' | sed 's|billingAccounts/||')
gcloud billing budgets create --billing-account="$BILLING" \
  --display-name="redpen" --budget-amount=100INR \
  --filter-projects="projects/${PROJECT_ID}" \
  --threshold-rule=percent=0.5 --threshold-rule=percent=0.9 --threshold-rule=percent=1.0
```

The currency must match your billing account's currency. A budget **alerts**, it does not
stop spending. redpen's own spending cap (in Firestore) is what stops reviews.

## 12. Teardown (stop all billing)

```bash
gcloud run services delete "$SERVICE" --region "$REGION" --quiet
for S in redpen-webhook-secret redpen-private-key redpen-dashboard-token; do
  gcloud secrets delete "$S" --quiet
done
gcloud artifacts repositories delete cloud-run-source-deploy --location "$REGION" --quiet
```

Firestore's free tier covers redpen's small usage; to remove everything, delete the project:
`gcloud projects delete "$PROJECT_ID"`. Also uninstall or delete the GitHub App.
