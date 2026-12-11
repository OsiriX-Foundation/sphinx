data "exoscale_template" "ubuntu" {
  zone = var.zone
  name = var.ubuntu_template_name
}

resource "exoscale_compute_instance" "integration" {
  name                     = var.instance_name
  zone                     = var.zone
  type                     = var.instance_type
  template_id              = data.exoscale_template.ubuntu.id
  disk_size                = var.root_disk_gib
  ipv6                     = false
  destroy_protected        = true
  security_group_ids       = [exoscale_security_group.integration.id]
  block_storage_volume_ids = [exoscale_block_storage_volume.state.id]
  user_data = templatefile("${path.module}/cloud-init.yaml", {
    ssh_public_key = jsonencode(trimspace(var.administrator_ssh_public_key))
    bootstrap      = indent(6, file("${path.module}/bootstrap.sh"))
  })

  lifecycle {
    # Exoscale refreshes IDs for published templates. Rebuilds are deliberate.
    ignore_changes  = [template_id]
    prevent_destroy = true
  }
}
