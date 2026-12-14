"""Clientes boto3 com suporte a LocalStack (endpoint override) e retries adaptativos."""
import json

import boto3
from botocore.config import Config

from app.config import get_settings

_SHARED = Config(retries={"max_attempts": 3, "mode": "adaptive"})


def _endpoint() -> str | None:
    return get_settings().aws_endpoint_url or None


def s3_client():
    s = get_settings()
    return boto3.client("s3", region_name=s.aws_region, endpoint_url=_endpoint(), config=_SHARED)


def sqs_client():
    s = get_settings()
    return boto3.client("sqs", region_name=s.aws_region, endpoint_url=_endpoint(), config=_SHARED)


def eventbridge_client():
    s = get_settings()
    return boto3.client("events", region_name=s.aws_region, endpoint_url=_endpoint(), config=_SHARED)


def textract_client():
    s = get_settings()
    return boto3.client("textract", region_name=s.aws_region, endpoint_url=_endpoint(), config=_SHARED)


def get_queue_url(queue_name: str | None = None) -> str:
    s = get_settings()
    name = queue_name or s.sqs_queue_name
    return sqs_client().get_queue_url(QueueName=name)["QueueUrl"]


def publish_event(detail: dict, source: str = "audit-system") -> None:
    """Publica evento no EventBridge — o gatilho lógico para Lambda -> SQS."""
    s = get_settings()
    eventbridge_client().put_events(
        Entries=[{
            "Source": source,
            "DetailType": "document.uploaded",
            "Detail": json.dumps(detail),
            "EventBusName": s.eventbus_name,
        }]
    )


def send_to_queue(payload: dict) -> None:
    s = get_settings()
    sqs_client().send_message(
        QueueUrl=get_queue_url(),
        MessageBody=json.dumps(payload),
        MessageAttributes={
            "doc-id": {"DataType": "String", "StringValue": payload.get("document_id", "unknown")}
        },
    )
