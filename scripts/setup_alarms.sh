#!/bin/bash
# Alarmes CloudWatch para a AWS real (LocalStack emula CloudWatch/SNS no básico).
# Env: SNS_TOPIC_ARN (arn do tópico de notificação), AWS_ENDPOINT (vazio = AWS real).
set -e
EP=""
if [ -n "$AWS_ENDPOINT" ]; then EP="--endpoint-url $AWS_ENDPOINT"; fi

DLQ_ARN=$($EP aws sqs get-queue-arn --queue-name audit-processing-dlq --query 'arn' --output text)

# Alarme 1: mensagens que caem na DLQ (falhas de processamento persistentes)
aws $EP cloudwatch put-metric-alarm \
    --alarm-name audit-dlq-overflow \
    --namespace AWS/SQS --metric-name NumberOfMessagesReceived \
    --statistic Sum --period 300 --evaluation-count 1 \
    --comparison-operator GreaterThan --threshold 0 \
    --dimensions "QueueName=audit-processing-dlq" \
    --alarm-actions "$SNS_TOPIC_ARN"

# Alarme 2: backlog na fila principal (worker parado/lento)
aws $EP cloudwatch put-metric-alarm \
    --alarm-name audit-queue-backlog \
    --namespace AWS/SQS --metric-name ApproximateVisibleMessageCount \
    --statistic Maximum --period 300 --evaluation-count 2 \
    --comparison-operator GreaterThan --threshold 10 \
    --dimensions "QueueName=audit-processing-queue" \
    --alarm-actions "$SNS_TOPIC_ARN"

echo "[setup_alarms] alarmes de DLQ e backlog registrados"
