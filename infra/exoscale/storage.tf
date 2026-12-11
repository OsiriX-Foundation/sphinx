resource "exoscale_block_storage_volume" "state" {
  name = "${var.instance_name}-state"
  zone = var.zone
  size = var.block_volume_gib

  lifecycle {
    prevent_destroy = true
  }
}
