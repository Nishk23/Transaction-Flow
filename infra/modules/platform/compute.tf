variable "boundary" { type = string }
locals {
  handlers = { api = "flow.api.handler", worker = "flow.worker.handler", failure = "flow.worker.failure" }
}
resource "aws_cloudwatch_log_group" "logs" {
  for_each          = local.handlers
  name              = "/aws/lambda/${local.name}-${each.key}"
  retention_in_days = var.logs
}
resource "aws_iam_role" "fn" {
  for_each             = local.handlers
  name                 = "${local.name}-${each.key}"
  permissions_boundary = var.boundary
  assume_role_policy   = jsonencode({ Version = "2012-10-17", Statement = [{ Effect = "Allow", Principal = { Service = "lambda.amazonaws.com" }, Action = "sts:AssumeRole" }] })
}
resource "aws_iam_role_policy" "fn" {
  for_each = local.handlers
  role     = aws_iam_role.fn[each.key].id
  name     = "runtime"
  policy = jsonencode({ Version = "2012-10-17", Statement = concat([
    { Effect = "Allow", Action = each.key == "api" ? "kms:Decrypt" : "kms:GenerateDataKey", Resource = aws_kms_key.data["results"].arn, Condition = { StringEquals = { "kms:ViaService" = "s3.${var.region}.amazonaws.com" } } },
    { Effect = "Allow", Action = ["logs:CreateLogStream", "logs:PutLogEvents"], Resource = "${aws_cloudwatch_log_group.logs[each.key].arn}:*" },
    { Effect = "Allow", Action = each.key == "api" ? ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:Query"] : ["dynamodb:GetItem", "dynamodb:PutItem"], Resource = aws_dynamodb_table.jobs.arn },
    { Effect = "Allow", Action = each.key == "api" ? "s3:GetObject" : "s3:PutObject", Resource = "${local.output.arn}/${each.key == "failure" ? "diagnostics" : "results"}/*" }
    ], each.key == "failure" ? [] : [
    { Effect = "Allow", Action = each.key == "api" ? "kms:GenerateDataKey" : "kms:Decrypt", Resource = aws_kms_key.data["input"].arn, Condition = { StringEquals = { "kms:ViaService" = "s3.${var.region}.amazonaws.com" } } },
    { Effect = "Allow", Action = each.key == "api" ? "s3:PutObject" : "s3:GetObjectVersion", Resource = "${local.input.arn}/inputs/*" }],
  each.key == "api" ? [] : [{ Effect = "Allow", Action = ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:GetQueueAttributes"], Resource = local.queues[each.key].arn }]) })
}
resource "aws_lambda_function" "fn" {
  for_each                       = local.handlers
  function_name                  = "${local.name}-${each.key}"
  role                           = aws_iam_role.fn[each.key].arn
  filename                       = "../../build/lambda.zip"
  source_code_hash               = filebase64sha256("../../build/lambda.zip")
  handler                        = each.value
  runtime                        = "python3.13"
  architectures                  = ["x86_64"]
  timeout                        = each.key == "worker" ? 120 : each.key == "failure" ? 30 : 20
  memory_size                    = each.key == "worker" ? 1024 : 256
  reserved_concurrent_executions = var.limits[each.key]
  environment {
    variables = { INPUT_KMS_KEY = aws_kms_key.data["input"].arn, INPUT = local.input.id, OUTPUT = local.output.id, TABLE = aws_dynamodb_table.jobs.name, DAYS = tostring(var.days), MAX_BYTES = tostring(var.max_bytes), MAX_ROWS = tostring(var.max_rows), FLOW_SERVICE = each.key, POWERTOOLS_METRICS_NAMESPACE = local.name }
  }
  depends_on = [aws_iam_role_policy.fn]
}
resource "aws_lambda_event_source_mapping" "queue" {
  for_each                           = local.queues
  event_source_arn                   = each.value.arn
  function_name                      = aws_lambda_function.fn[each.key].arn
  batch_size                         = each.key == "worker" ? 2 : 5
  maximum_batching_window_in_seconds = 0
  function_response_types            = ["ReportBatchItemFailures"]
  scaling_config { maximum_concurrency = var.limits[each.key] }
}
