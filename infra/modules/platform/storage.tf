variable "name" { type = string }
variable "region" { type = string }
variable "account" { type = string }
variable "days" {
  default = 30
  validation {
    condition     = var.days >= 16 && floor(var.days) == var.days
    error_message = "Keep at least 16 full days."
  }
}
variable "max_bytes" { default = 10485760 }
variable "max_rows" { default = 100000 }
variable "logs" { default = 14 }
variable "limits" {
  default = { api = 5, worker = 4, failure = 2 }
  validation {
    condition     = var.limits.worker >= 2 && var.limits.failure >= 2 && var.limits.api >= 1
    error_message = "Queue consumers require at least two slots."
  }
}
locals {
  name   = var.name
  input  = aws_s3_bucket.data["input"]
  output = aws_s3_bucket.data["results"]
}
resource "aws_s3_bucket" "data" {
  for_each = toset(["input", "results"])
  bucket   = "${local.name}-${each.key}-${var.account}-${var.region}"
}
resource "aws_s3_bucket_public_access_block" "all" {
  for_each                = aws_s3_bucket.data
  bucket                  = each.value.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}
resource "aws_s3_bucket_versioning" "all" {
  for_each = aws_s3_bucket.data
  bucket   = each.value.id
  versioning_configuration { status = "Enabled" }
}
resource "aws_s3_bucket_server_side_encryption_configuration" "all" {
  for_each = aws_s3_bucket.data
  bucket   = each.value.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm     = "aws:kms"
      kms_master_key_id = aws_kms_key.data[each.key].arn
    }
  }
}
resource "aws_s3_bucket_policy" "tls" {
  for_each = aws_s3_bucket.data
  bucket   = each.value.id
  policy   = jsonencode({ Version = "2012-10-17", Statement = [{ Effect = "Deny", Principal = "*", Action = "s3:*", Resource = [each.value.arn, "${each.value.arn}/*"], Condition = { Bool = { "aws:SecureTransport" = "false" } } }] })
}
resource "aws_s3_bucket_lifecycle_configuration" "all" {
  for_each = aws_s3_bucket_versioning.all
  bucket   = each.value.bucket
  rule {
    id     = "retention"
    status = "Enabled"
    filter {}
    expiration { days = var.days + 1 }
    noncurrent_version_expiration { noncurrent_days = var.days + 1 }
    abort_incomplete_multipart_upload { days_after_initiation = 1 }
  }
}
resource "aws_dynamodb_table" "jobs" {
  name         = local.name
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "PK"
  range_key    = "SK"
  dynamic "attribute" {
    for_each = toset(["PK", "SK"])
    content {
      name = attribute.value
      type = "S"
    }
  }
  ttl {
    enabled        = true
    attribute_name = "expires_at"
  }
  point_in_time_recovery { enabled = true }
  server_side_encryption { enabled = true }
}
resource "aws_sqs_queue" "dead" {
  name                       = "${local.name}-dead"
  message_retention_seconds  = 1209600
  visibility_timeout_seconds = 180
  sqs_managed_sse_enabled    = true
}
resource "aws_sqs_queue" "work" {
  name                       = "${local.name}-work"
  message_retention_seconds  = 345600
  visibility_timeout_seconds = 720
  sqs_managed_sse_enabled    = true
  redrive_policy             = jsonencode({ deadLetterTargetArn = aws_sqs_queue.dead.arn, maxReceiveCount = 5 })
}
resource "aws_sqs_queue_redrive_allow_policy" "source" {
  queue_url            = aws_sqs_queue.dead.url
  redrive_allow_policy = jsonencode({ redrivePermission = "byQueue", sourceQueueArns = [aws_sqs_queue.work.arn] })
}
locals {
  queues = { worker = aws_sqs_queue.work, failure = aws_sqs_queue.dead }
}
resource "aws_sqs_queue_policy" "policy" {
  for_each  = local.queues
  queue_url = each.value.url
  policy    = jsonencode({ Version = "2012-10-17", Statement = concat([{ Effect = "Deny", Principal = "*", Action = "sqs:*", Resource = each.value.arn, Condition = { Bool = { "aws:SecureTransport" = "false" } } }], each.key == "worker" ? [{ Effect = "Allow", Principal = { Service = "s3.amazonaws.com" }, Action = "sqs:SendMessage", Resource = each.value.arn, Condition = { ArnEquals = { "aws:SourceArn" = local.input.arn }, StringEquals = { "aws:SourceAccount" = var.account } } }] : []) })
}
resource "aws_s3_bucket_notification" "input" {
  bucket = local.input.id
  queue {
    queue_arn     = aws_sqs_queue.work.arn
    events        = ["s3:ObjectCreated:*"]
    filter_prefix = "inputs/"
  }
  depends_on = [aws_sqs_queue_policy.policy, aws_s3_bucket_versioning.all]
}
resource "aws_kms_key" "data" {
  for_each            = aws_s3_bucket.data
  enable_key_rotation = true
  description         = "Reference data key for ${each.key}"
}
