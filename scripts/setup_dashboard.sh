#!/bin/bash
# Dashboard CloudWatch: latência por step/tenant (EMF), DLQ e backlog.
# Requer o CloudWatch Agent capturando EMF do stdout do worker (AUDIT_EMF_ENABLED=true).
set -e

cat > /tmp/audit-dashboard.json <<'EOF'
{
  "widgets": [
    {
      "type": "line",
      "name": "Latência p50 por step (tenant)",
      "target": [
        {"id": "a", "namespace": "audit-pipeline", "metric": "duration_ms",
         "stats": "p50", "label": "tenant", "period": 300},
        {"id": "b", "namespace": "audit-pipeline", "metric": "duration_ms",
         "stats": "p50", "label": "step", "period": 300}
      ],
      "x": 0, "y": 0, "width": 12, "height": 6
    },
    {
      "type": "singleValue",
      "name": "DLQ: mensagens",
      "target": [
        {"id": "c", "namespace": "AWS/SQS", "metric": "NumberOfMessagesSent",
         "stats": "Sum", "dimensions": {"QueueName": "audit-processing-dlq"},
         "period": 300, "label": "DLQ"}
      ],
      "x": 12, "y": 0, "width": 6, "height": 6
    },
    {
      "type": "line",
      "name": "Backlog da fila principal",
      "target": [
        {"id": "d", "namespace": "AWS/SQS", "metric": "ApproximateVisibleMessageCount",
         "stats": "Maximum", "dimensions": {"QueueName": "audit-processing-queue"},
         "period": 300, "label": "fila"}
      ],
      "x": 18, "y": 0, "width": 6, "height": 6
    }
  ]
}
EOF

aws cloudwatch put-dashboard \
    --dashboard-name audit-pipeline \
    --dashboard-body file:///tmp/audit-dashboard.json

echo "[setup_dashboard] dashboard audit-pipeline criado/atualizado"
