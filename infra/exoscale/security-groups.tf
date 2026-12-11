resource "exoscale_security_group" "integration" {
  name        = var.instance_name
  description = "SPHINX integration. SSH administration and approved RIS HTTPS."
}

resource "exoscale_security_group_rule" "ssh" {
  for_each          = var.administration_cidrs
  security_group_id = exoscale_security_group.integration.id
  cidr              = each.value
  protocol          = "TCP"
  type              = "INGRESS"
  start_port        = 22
  end_port          = 22
  description       = "SPHINX administration"
}

resource "exoscale_security_group_rule" "https" {
  for_each          = var.global_access_cidrs
  security_group_id = exoscale_security_group.integration.id
  cidr              = each.value
  protocol          = "TCP"
  type              = "INGRESS"
  start_port        = 443
  end_port          = 443
  description       = "Approved Global Access RIS source"
}
