locals {
  charts = concat(
    [for m in ["Count", "Latency", "4xx", "5xx"] : { title = "API ${m}", stat = m == "Latency" ? "p95" : "Sum", metrics = [["AWS/ApiGateway", m, "ApiId", aws_apigatewayv2_api.api.id]] }],
    [for m in ["Invocations", "Errors", "Duration", "Throttles"] : { title = "Lambda ${m}", stat = m == "Duration" ? "Maximum" : "Sum", metrics = [for fn in aws_lambda_function.fn : ["AWS/Lambda", m, "FunctionName", fn.function_name]] }],
    [for m in ["ApproximateNumberOfMessagesVisible", "ApproximateAgeOfOldestMessage"] : { title = m, stat = "Maximum", metrics = [for q in local.queues : ["AWS/SQS", m, "QueueName", q.name]] }],
  [for m in ["Completed", "Failed", "DeadLetters", "ProcessedRecords", "ProcessingDuration", "Retry"] : { title = m, stat = m == "ProcessingDuration" ? "p95" : "Sum", metrics = [[local.name, m, "Application", "flow"]] }])
  alarms = merge({
    age    = ["AWS/SQS", "ApproximateAgeOfOldestMessage", "QueueName", aws_sqs_queue.work.name, 900]
    dlq    = [local.name, "DeadLetters", "Application", "flow", 1]
    depth  = ["AWS/SQS", "ApproximateNumberOfMessagesVisible", "QueueName", aws_sqs_queue.dead.name, 1]
    failed = [local.name, "Failed", "Application", "flow", 1]
    api5xx = ["AWS/ApiGateway", "5xx", "ApiId", aws_apigatewayv2_api.api.id, 1]
  }, { for k, fn in aws_lambda_function.fn : k => ["AWS/Lambda", "Errors", "FunctionName", fn.function_name, 1] })
}
resource "aws_cloudwatch_dashboard" "main" {
  dashboard_name = local.name
  dashboard_body = jsonencode({ widgets = [for i, c in local.charts : { type = "metric", x = (i % 2) * 12, y = floor(i / 2) * 6, width = 12, height = 6, properties = merge(c, { region = var.region, period = 300, view = "timeSeries" }) }] })
}
resource "aws_cloudwatch_metric_alarm" "health" {
  for_each            = local.alarms
  alarm_name          = "${local.name}-${each.key}"
  namespace           = each.value[0]
  metric_name         = each.value[1]
  dimensions          = { (each.value[2]) = each.value[3] }
  comparison_operator = "GreaterThanOrEqualToThreshold"
  threshold           = tonumber(each.value[4])
  statistic           = contains(["age", "depth"], each.key) ? "Maximum" : "Sum"
  period              = 300
  evaluation_periods  = 1
  treat_missing_data  = "notBreaching"
}
