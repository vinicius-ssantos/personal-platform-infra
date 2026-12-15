terraform {
  required_version = ">= 1.6.0"
}

# The VPS is externally owned. This root manages inventory metadata only.
# No cloud provider, provisioner, API credentials or server lifecycle.
resource "terraform_data" "existing_vps" {
  input = {
    provider       = var.provider_name
    hostname       = var.hostname
    ipv4_address   = var.ipv4_address
    operator_user  = var.operator_user
    lifecycle_mode = "external"
  }

  lifecycle {
    prevent_destroy = true
  }
}

output "inventory" {
  value     = terraform_data.existing_vps.output
  sensitive = true
}
