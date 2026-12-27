terraform {
  required_version = "~> 1.14.0"
  required_providers {
    aws = { source = "hashicorp/aws", version = "6.36.0" }
  }
}
provider "aws" {
  region              = var.region
  allowed_account_ids = [var.account]
  default_tags {
    tags = { Project = "transaction-flow", Environment = "dev" }
  }
}
variable "region" {
  default = "eu-central-1"
}
variable "account" {
  type = string
}
terraform {
  backend "s3" {
    encrypt      = true
    use_lockfile = true
  }
}
