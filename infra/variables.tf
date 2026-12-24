# Input variables for the Predylics infrastructure.
#
# Nothing business-related is hard-coded: the project, region, image and service
# name all come from these variables (or their defaults).

variable "project_id" {
  description = "Google Cloud project id (e.g. predylics-test-518423)."
  type        = string
}

variable "region" {
  description = "Google Cloud region for every resource."
  type        = string
  default     = "europe-west1"
}

variable "image" {
  description = "Full Artifact Registry image URL to deploy (repo/image:tag)."
  type        = string
}

variable "service_name" {
  description = "Cloud Run service name."
  type        = string
  default     = "predylics"
}
