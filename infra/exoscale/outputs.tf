output "instance_ipv4" {
  value = exoscale_compute_instance.integration.public_ip_address
}

output "state_volume_id" {
  value = exoscale_block_storage_volume.state.id
}
