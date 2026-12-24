# Provider and Terraform version constraints.
#
# The test asks for representative HCL, not a full apply. These files are
# written so that `terraform fmt -check` and `terraform validate` pass without
# any credentials (validate only needs the provider schema, not a project).

terraform {
  required_version = ">= 1.5"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 6.0"
    }
  }
}
