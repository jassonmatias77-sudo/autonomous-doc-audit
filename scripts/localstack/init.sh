#!/bin/bash
# Executado pelo LocalStack quando o container fica pronto.
# Ordem: DLQ primeiro (arn necessário para a política de redrive da fila principal).

awslocal s3 mb s3://audit-documents
awslocal events create-event-bus --name audit-events

awslocal sqs create-queue --queue-name audit-processing-dlq
DLQ_ARN=$(awslocal sqs get-queue-arn --queue-name audit-processing-dlq --query 'arn' --output text)

REDRIVE=$(jq -n --arg arn "$DLQ_ARN" '{maxReceiveCount: 3, sqsManagedDlq: $arn}' | jq -r .)
awslocal sqs create-queue --queue-name audit-processing-queue \
    --attributes RedrivePolicy="$REDRIVE"

echo "[localstack-init] bucket, event bus, DLQ e fila com redrive (maxReceiveCount=3) criados"
