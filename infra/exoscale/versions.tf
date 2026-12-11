terraform {
  required_version = "~> 1.14.0"
  required_providers {
    exoscale = {
      source  = "exoscale/exoscale"
      version = "0.78.1"
    }
  }
}

# The provider reads EXOSCALE_API_KEY and EXOSCALE_API_SECRET at runtime.
provider "exoscale" {}
