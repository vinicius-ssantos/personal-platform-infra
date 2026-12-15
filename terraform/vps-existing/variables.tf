variable "provider_name" {
  type    = string
  default = "hostinger"
  validation {
    condition     = contains(["hostinger", "external"], var.provider_name)
    error_message = "Only an externally owned VPS is supported."
  }
}

variable "hostname" {
  type = string
  validation {
    condition     = can(regex("^[a-zA-Z0-9][a-zA-Z0-9.-]{0,252}$", var.hostname))
    error_message = "Invalid hostname."
  }
}

variable "ipv4_address" {
  type = string
  validation {
    condition     = can(cidrnetmask("${var.ipv4_address}/32"))
    error_message = "An IPv4 address is required."
  }
}

variable "operator_user" {
  type    = string
  default = "deploy"
  validation {
    condition     = can(regex("^[a-z_][a-z0-9_-]{0,31}$", var.operator_user)) && var.operator_user != "root"
    error_message = "Use a dedicated non-root operator."
  }
}
