# Order API Runbook

## Timeout investigation

Search application logs for `OrderTimeoutError` and verify `request_timeout_seconds` in `config/service.yaml`.

## Endpoint

The order lookup endpoint is `/api/orders/{orderId}`.
