variable "environment" {
  type = string
}

variable "recording_retention_days" {
  description = "Matches the app-level default (Backend/api's Tenant.recording_retention_days, app/retention.py's daily purge job) — this bucket lifecycle rule is a second, independent enforcement layer (defense in depth, phase-6 doc §4), not a replacement for the app-level per-tenant job."
  type        = number
  default     = 90
}

variable "recording_transition_to_ia_days" {
  description = "phase-6 doc §5: 'S3 lifecycle (recordings -> IA at 30 d, delete per retention policy)'"
  type        = number
  default     = 30
}
