output "configuration" {
  value = {
    sender        = oci_email_sender.this.email_address
    smtp_endpoint = data.oci_email_configuration.regional.smtp_submit_endpoint
    dkim_cname = {
      name   = oci_email_dkim.this.dns_subdomain_name
      target = oci_email_dkim.this.cname_record_value
    }
  }
}
