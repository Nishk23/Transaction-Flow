variable "boundary" { type = string }
module "platform" {
  source   = "../modules/platform"
  name     = "flow-dev"
  region   = var.region
  account  = var.account
  boundary = var.boundary
}
output "config" { value = module.platform.config }
