variable "instance_name" {
  type    = string
  default = "sphinx-integration"
}

variable "zone" {
  type    = string
  default = "ch-gva-2"

  validation {
    condition     = contains(["ch-gva-2", "ch-dk-2"], var.zone)
    error_message = "Choose a Swiss Exoscale zone and verify Block Storage availability."
  }
}

variable "instance_type" {
  type    = string
  default = "standard.extra-large"
}

variable "ubuntu_template_name" {
  type    = string
  default = "Linux Ubuntu 24.04 LTS 64-bit"
}

variable "root_disk_gib" {
  type    = number
  default = 50
}

variable "block_volume_gib" {
  type    = number
  default = 100
}

variable "administrator_ssh_public_key" {
  type = string

  validation {
    condition     = can(regex("^ssh-ed25519 [A-Za-z0-9+/=]+( [^\r\n]*)?$", trimspace(var.administrator_ssh_public_key)))
    error_message = "Supply a single OpenSSH Ed25519 public key."
  }
}

variable "administration_cidrs" {
  type = set(string)

  validation {
    condition = length(var.administration_cidrs) > 0 && alltrue([
      for cidr in var.administration_cidrs :
      can(cidrnetmask(cidr)) && !endswith(cidr, "/0")
    ])
    error_message = "Supply at least one approved, scoped IPv4 administration CIDR."
  }
}

variable "global_access_cidrs" {
  type    = set(string)
  default = []

  validation {
    condition = alltrue([
      for cidr in var.global_access_cidrs :
      can(cidrnetmask(cidr)) && !endswith(cidr, "/0")
    ])
    error_message = "Use approved, scoped IPv4 RIS CIDRs, or leave HTTPS closed."
  }
}
