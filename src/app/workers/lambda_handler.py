"""Lambda gatilho: S3 ObjectCreated -> normaliza evento -> envia à fila SQS.

Deploy (LocalStack): scripts/deploy_lambda.sh. Na AWS real: o EventBridge Rule
("document.uploaded") também pode apontar para esta função.
"""
import json


def lambda_handler(event: dict, context=None) -> dict:
    from app.aws.clients import send_to_queue

    records = []
    for rec in event.get("Records", []):
        if "s3" in rec:
            bucket = rec["s3"]["bucket"]["name"]
            key = rec["s3"]["object"]["key"]
            records.append({"document_id": key.split("/")[0], "key": key,
                            "bucket": bucket, "filename": key.split("/")[-1]})

    for r in records:
        send_to_queue(r)
    return {"sent": len(records)}
