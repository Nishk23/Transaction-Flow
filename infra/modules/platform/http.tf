resource "aws_cognito_user_pool" "users" {
  name = local.name
  admin_create_user_config { allow_admin_create_user_only = true }
  password_policy {
    minimum_length    = 14
    require_lowercase = true
    require_uppercase = true
    require_numbers   = true
    require_symbols   = true
  }
}
resource "aws_cognito_user_pool_domain" "login" {
  domain       = "${local.name}-${var.account}"
  user_pool_id = aws_cognito_user_pool.users.id
}
resource "aws_cognito_resource_server" "jobs" {
  identifier   = "flow"
  name         = "jobs"
  user_pool_id = aws_cognito_user_pool.users.id
  scope {
    scope_name        = "jobs"
    scope_description = "Manage own jobs"
  }
}
resource "aws_cognito_user_pool_client" "cli" {
  name                                 = local.name
  user_pool_id                         = aws_cognito_user_pool.users.id
  generate_secret                      = false
  allowed_oauth_flows_user_pool_client = true
  allowed_oauth_flows                  = ["code"]
  allowed_oauth_scopes                 = concat(["openid"], tolist(aws_cognito_resource_server.jobs.scope_identifiers))
  supported_identity_providers         = ["COGNITO"]
  callback_urls                        = ["http://127.0.0.1:8765/callback"]
  prevent_user_existence_errors        = "ENABLED"
  enable_token_revocation              = true
}
resource "aws_apigatewayv2_api" "api" {
  name          = local.name
  protocol_type = "HTTP"
}
resource "aws_apigatewayv2_authorizer" "auth" {
  api_id           = aws_apigatewayv2_api.api.id
  name             = "users"
  authorizer_type  = "JWT"
  identity_sources = ["$request.header.Authorization"]
  jwt_configuration {
    audience = [aws_cognito_user_pool_client.cli.id]
    issuer   = "https://${aws_cognito_user_pool.users.endpoint}"
  }
}
resource "aws_apigatewayv2_integration" "api" {
  api_id                 = aws_apigatewayv2_api.api.id
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_function.fn["api"].invoke_arn
  payload_format_version = "2.0"
}
resource "aws_apigatewayv2_route" "jobs" {
  for_each             = toset(["POST /api/v1/jobs", "GET /api/v1/jobs", "GET /api/v1/jobs/{job_id}", "GET /api/v1/jobs/{job_id}/result"])
  api_id               = aws_apigatewayv2_api.api.id
  route_key            = each.key
  target               = "integrations/${aws_apigatewayv2_integration.api.id}"
  authorization_type   = "JWT"
  authorizer_id        = aws_apigatewayv2_authorizer.auth.id
  authorization_scopes = ["flow/jobs"]
}
resource "aws_lambda_permission" "api" {
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.fn["api"].function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.api.execution_arn}/*/*/api/v1/jobs*"
}
resource "aws_cloudwatch_log_group" "http" {
  name              = "/aws/apigateway/${local.name}"
  retention_in_days = var.logs
}
resource "aws_apigatewayv2_stage" "dev" {
  api_id      = aws_apigatewayv2_api.api.id
  name        = "$default"
  auto_deploy = true
  default_route_settings {
    throttling_rate_limit  = 5
    throttling_burst_limit = 10
  }
  access_log_settings {
    destination_arn = aws_cloudwatch_log_group.http.arn
    format          = jsonencode({ requestId = "$context.requestId", route = "$context.routeKey", status = "$context.status", latency = "$context.responseLatency" })
  }
}
output "config" {
  value = { api = aws_apigatewayv2_api.api.api_endpoint, pool = aws_cognito_user_pool.users.id, client = aws_cognito_user_pool_client.cli.id, domain = "https://${aws_cognito_user_pool_domain.login.domain}.auth.${var.region}.amazoncognito.com", input = local.input.id, output = local.output.id, queues = { for k, q in local.queues : k => q.url }, table = aws_dynamodb_table.jobs.name, dashboard = local.name }
}
