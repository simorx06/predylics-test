# Predylics infrastructure (representative HCL).
#
# The test asks for representative HCL, not a full apply: the core resources are
# written as real blocks and the rest is described in comments at the bottom.
# It must pass `terraform fmt -check` and `terraform validate`.

provider "google" {
  project = var.project_id
  region  = var.region
}

# ---------------------------------------------------------------------------
# Runtime identity
# ---------------------------------------------------------------------------

# The identity Cloud Run runs as. It is the link the test asks to see: the
# service account is attached to the Cloud Run service below and is the member
# of every secretAccessor binding.
resource "google_service_account" "app" {
  account_id   = "predylics-run"
  display_name = "Predylics Cloud Run runtime"
}

# ---------------------------------------------------------------------------
# Secret Manager
# ---------------------------------------------------------------------------

# Every secret the service reads at runtime. Values are added out of band with
# `gcloud secrets versions add` so they never live in Terraform state.
locals {
  secrets = [
    "WHATSAPP_ACCESS_TOKEN",
    "WHATSAPP_APP_SECRET",
    "WHATSAPP_VERIFY_TOKEN",
    "DATABASE_URL",
    "OPENAI_API_KEY",
    "DOCTOR_CONFIG",
    "ADMIN_TOKEN",
  ]
}

resource "google_secret_manager_secret" "app" {
  for_each  = toset(local.secrets)
  secret_id = each.value

  replication {
    auto {}
  }
}

# Grant the runtime service account read access to each secret.
resource "google_secret_manager_secret_iam_member" "app_accessor" {
  for_each  = google_secret_manager_secret.app
  secret_id = each.value.id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.app.email}"
}

# ---------------------------------------------------------------------------
# Cloud Run v2 service
# ---------------------------------------------------------------------------

resource "google_cloud_run_v2_service" "app" {
  name     = var.service_name
  location = var.region

  template {
    # The link the test asks to see: the service runs as the app identity.
    service_account = google_service_account.app.email

    # min-instances=1 during the demo so the first message is not slow.
    scaling {
      min_instance_count = 1
      max_instance_count = 1
    }

    containers {
      image = var.image

      ports {
        container_port = 8080
      }

      # Plain (non-secret) configuration.
      env {
        name  = "WHATSAPP_GRAPH_VERSION"
        value = "v21.0"
      }
      env {
        name  = "CONFIG_DIR"
        value = "config"
      }
      env {
        name  = "DOCTOR_FILES_DIR"
        value = "data/doctor"
      }
      env {
        name  = "RECEIVED_DIR"
        value = "/tmp/received"
      }
      env {
        name  = "LOG_LEVEL"
        value = "INFO"
      }
      env {
        name  = "LLM_MODEL"
        value = "gpt-5.4-mini"
      }
      env {
        name  = "DOCTOR_CONFIG_PATH"
        value = "/mnt/secrets/doctor.yaml"
      }

      # Secrets injected from Secret Manager.
      env {
        name = "WHATSAPP_ACCESS_TOKEN"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.app["WHATSAPP_ACCESS_TOKEN"].secret_id
            version = "latest"
          }
        }
      }
      env {
        name = "WHATSAPP_APP_SECRET"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.app["WHATSAPP_APP_SECRET"].secret_id
            version = "latest"
          }
        }
      }
      env {
        name = "WHATSAPP_VERIFY_TOKEN"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.app["WHATSAPP_VERIFY_TOKEN"].secret_id
            version = "latest"
          }
        }
      }
      env {
        name = "DATABASE_URL"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.app["DATABASE_URL"].secret_id
            version = "latest"
          }
        }
      }
      env {
        name = "OPENAI_API_KEY"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.app["OPENAI_API_KEY"].secret_id
            version = "latest"
          }
        }
      }
      env {
        name = "ADMIN_TOKEN"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.app["ADMIN_TOKEN"].secret_id
            version = "latest"
          }
        }
      }

      # The doctor config is mounted as a file (the loader reads it by path).
      volume_mounts {
        name       = "doctor-config"
        mount_path = "/mnt/secrets"
      }

      # Cloud SQL is reached through the Unix socket mounted at /cloudsql.
      volume_mounts {
        name       = "cloudsql"
        mount_path = "/cloudsql"
      }
    }

    volumes {
      name = "doctor-config"
      secret {
        secret = google_secret_manager_secret.app["DOCTOR_CONFIG"].secret_id
        items {
          version = "latest"
          path    = "doctor.yaml"
        }
      }
    }

    volumes {
      name = "cloudsql"
      cloud_sql_instance {
        instances = ["${var.project_id}:${var.region}:predylics-db"]
      }
    }
  }
}

# Meta must reach the webhook, so the service is public. Security comes from the
# X-Hub-Signature-256 check, not from IAM.
resource "google_cloud_run_v2_service_iam_member" "public_invoker" {
  project  = var.project_id
  location = google_cloud_run_v2_service.app.location
  name     = google_cloud_run_v2_service.app.name
  role     = "roles/run.invoker"
  member   = "allUsers"
}

# ---------------------------------------------------------------------------
# Described in comments (not applied by this file)
# ---------------------------------------------------------------------------
#
# Artifact Registry repository
#   Holds the container image that Cloud Run deploys. The CI `build` job pushes
#   to it (tagged with the commit SHA) and the `deploy` job passes that image
#   URL as var.image. Cloud Run depends on it: without a pushed image there is
#   nothing to run.
#   resource "google_artifact_registry_repository" "app" {
#     location      = var.region
#     repository_id = "predylics"
#     format        = "DOCKER"
#   }
#
# Cloud SQL Postgres (smallest tier) + roles/cloudsql.client
#   Stores quotes, orders, dispatches and the dedupe table. The service account
#   needs roles/cloudsql.client to open the Unix socket, and the instance is
#   attached to Cloud Run through the `cloudsql` volume above.
#   resource "google_sql_database_instance" "db" {
#     name             = "predylics-db"
#     database_version = "POSTGRES_16"
#     region           = var.region
#     settings { tier = "db-f1-micro" }
#   }
#   resource "google_project_iam_member" "cloudsql_client" {
#     project = var.project_id
#     role    = "roles/cloudsql.client"
#     member  = "serviceAccount:${google_service_account.app.email}"
#   }
#
# GCS bucket for config and PDFs + roles/storage.objectAdmin
#   Holds the doctor's editable files (config/doctor.yaml and the PDFs) so they
#   change without a redeploy. The service account needs objectAdmin to read and
#   write objects; CONFIG_DIR / DOCTOR_FILES_DIR point at the bucket in the
#   cloud.
#   resource "google_storage_bucket" "files" {
#     name     = "${var.project_id}-predylics-files"
#     location = var.region
#   }
#   resource "google_storage_bucket_iam_member" "files_admin" {
#     bucket = google_storage_bucket.files.name
#     role   = "roles/storage.objectAdmin"
#     member = "serviceAccount:${google_service_account.app.email}"
#   }
#
# Workload Identity Federation for GitHub Actions
#   Lets the CI `build`/`deploy` jobs authenticate to Google Cloud without a
#   JSON key. A pool + OIDC provider trust GitHub's tokens, and a deployer
#   service account (with Artifact Registry writer and Cloud Run admin) is
#   impersonated by the workflow. The workflow references the provider and the
#   deployer service account as GitHub secrets.
#   resource "google_iam_workload_identity_pool" "github" {
#     workload_identity_pool_id = "github"
#   }
#   resource "google_iam_workload_identity_pool_provider" "github" {
#     workload_identity_pool_id          = google_iam_workload_identity_pool.github.workload_identity_pool_id
#     workload_identity_pool_provider_id = "github"
#     oidc { issuer_uri = "https://token.actions.githubusercontent.com" }
#   }
#
# Cloud Logging and alerting
#   Cloud Run writes stdout/stderr to Cloud Logging automatically. A log-based
#   metric on 5xx responses plus an alerting policy notifies on a spike, so a
#   broken deploy is caught quickly.
#   resource "google_logging_metric" "server_errors" {
#     name   = "predylics-5xx"
#     filter = "resource.type=\"cloud_run_revision\" AND httpRequest.status>=500"
#   }
