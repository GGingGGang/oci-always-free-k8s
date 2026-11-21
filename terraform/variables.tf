variable "tenancy_ocid" {
  type = string
}

variable "user_ocid" {
  type = string
}

variable "fingerprint" {
  type = string
}

variable "private_key_path" {
  type = string
}

variable "region" {
  type = string
}

variable "compartment_ocid" {
  type = string
}

variable "ssh_authorized_keys" {
  type = string
}

variable "db_admin_password" {
  type      = string
  sensitive = true
}

variable "kubernetes_version" {
  type    = string
  default = "v1.34.2"
}

variable "allowed_cidr" {
  type        = string
  description = "공인 서비스 접근 허용 IP (e.g. 1.2.3.4/32)"
}

variable "object_storage_buckets" {
  type        = list(string)
  description = "Object Storage 버킷 목록 (OpenBao raft snapshot, Loki chunks 등)"
  default     = ["bao-snapshots"]
}

variable "email_sender_address" {
  type        = string
  description = "OCI Email Delivery 승인 발신 주소. 해당 주소의 도메인과 DKIM을 함께 구성한다."
  default     = null

  validation {
    condition     = var.email_sender_address == null || can(regex("^[^@[:space:]]+@[^@[:space:]]+\\.[^@[:space:]]+$", var.email_sender_address))
    error_message = "email_sender_address에는 도메인을 포함한 발신 주소를 입력하세요."
  }
}
