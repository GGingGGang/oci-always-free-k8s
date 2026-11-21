terraform {
  required_providers {
    oci = {
      source = "oracle/oci"
    }
  }
}

data "oci_email_configuration" "regional" {
  compartment_id = var.tenancy_ocid
}

resource "oci_email_email_domain" "this" {
  compartment_id = var.compartment_ocid
  name           = lower(split("@", var.sender_address)[1])
}

resource "oci_email_dkim" "this" {
  email_domain_id = oci_email_email_domain.this.id
}

resource "oci_email_sender" "this" {
  compartment_id = var.compartment_ocid
  email_address  = var.sender_address

  # OCI associates the sender with an existing domain by its email address.
  depends_on = [oci_email_email_domain.this]
}
