#!/usr/bin/env bash
set -euo pipefail

# Deploy the predylics service to Cloud Run.
# No secrets are stored in this file; secret values are referenced from
# Secret Manager via --set-secrets.

gcloud run deploy predylics \
  --source . \
  --region europe-west1 \
  --service-account predylics-run@predylics-test-518423.iam.gserviceaccount.com \
  --allow-unauthenticated \
  --min-instances 1 \
  --max-instances 1 \
  --port 8080 \
  --add-cloudsql-instances predylics-test-518423:europe-west1:predylics-db \
  --set-env-vars WHATSAPP_GRAPH_VERSION=v21.0,CONFIG_DIR=config,DOCTOR_FILES_DIR=data/doctor,RECEIVED_DIR=/tmp/received,LOG_LEVEL=INFO,DOCTOR_CONFIG_PATH=/mnt/secrets/doctor.yaml,LLM_MODEL=gpt-5.4-mini \
  --set-secrets WHATSAPP_ACCESS_TOKEN=WHATSAPP_ACCESS_TOKEN:latest,WHATSAPP_APP_SECRET=WHATSAPP_APP_SECRET:latest,WHATSAPP_VERIFY_TOKEN=WHATSAPP_VERIFY_TOKEN:latest,DATABASE_URL=DATABASE_URL:latest,OPENAI_API_KEY=OPENAI_API_KEY:latest,ADMIN_TOKEN=ADMIN_TOKEN:latest,/mnt/secrets/doctor.yaml=DOCTOR_CONFIG:latest
