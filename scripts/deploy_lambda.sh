#!/bin/bash
# Deploy da Lambda de gatilho no LocalStack (a mesma função roda na AWS real).
set -e
ENDPOINT=${AWS_ENDPOINT:-http://localhost:4566}

cd src
zip -r /tmp/lambda.zip app/ -x "app/api/*" "app/main.py"
aws --endpoint-url "$ENDPOINT" lambda create-function \
    --function-name audit-trigger \
    --runtime python3.11 \
    --role arn:aws:iam::000000000000:role/lambda-role \
    --handler app.workers.lambda_handler.lambda_handler \
    --zip-file fileb:///tmp/lambda.zip \
    --timeout 60 --memory-size 256

# Regra EventBridge: S3 ObjectCreated -> Lambda
aws --endpoint-url "$ENDPOINT" events put-rule \
    --name document-upload-rule --event-pattern \
    '{"source":["aws.s3"],"detail-type":["Object Created"],"detail":{"bucket":{"name":["audit-documents"]}}}'

aws --endpoint-url "$ENDPOINT" lambda add-permission \
    --function-name audit-trigger --statement-id eb \
    --action lambda:InvokeFunction --principal events.localstack

aws --endpoint-url "$ENDPOINT" events put-target \
    --rule document-upload-rule --target-id 1 \
    --arn "arn:aws:lambda:us-east-1:000000000000:function:audit-trigger"

echo "[deploy_lambda] função + regra registradas no LocalStack"
