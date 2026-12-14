"""Extração de texto/tabelas: Textract (AWS) com fallback local (pdfplumber).

Textract é serviço AWS Pro no LocalStack; por isso o modo `auto` usa
pdfplumber quando o endpoint aponta para LocalStack — o pipeline completo
continua idêntico, apenas a fonte de OCR muda.
"""
import io
import logging
from dataclasses import dataclass

from app.aws.clients import s3_client, textract_client
from app.config import get_settings

log = logging.getLogger("audit.ocr")


@dataclass
class TextBlock:
    kind: str  # "paragraph" | "table"
    text: str


def _textract_extract(file_bytes: bytes) -> list[TextBlock]:
    client = textract_client()
    blocks: list[TextBlock] = []

    # 1) Texto simples por linhas -> parágrafos
    text_resp = client.detect_document_text(Document={"Bytes": file_bytes})
    lines = [b["Text"] for b in text_resp["Blocks"] if b["BlockType"] == "LINE"]
    if lines:
        blocks.append(TextBlock("paragraph", "\n".join(lines)))

    # 2) Tabelas e forms
    analysis = client.analyze_document(
        Document={"Bytes": file_bytes},
        FeatureTypes=["TABLES", "FORMS"],
    )
    blocks_map = {b["Id"]: b for b in analysis["Blocks"]}

    def cell_text(cell_id: str) -> str:
        c = blocks_map[cell_id]
        return " ".join(
            blocks_map[rel["Id"]].get("Text", "")
            for rel in c.get("Relationships", [])
            if rel["Type"] == "CHILD"
        )

    for b in analysis["Blocks"]:
        if b["BlockType"] != "TABLE":
            continue
        rows: list[list[str]] = []
        for rel in b.get("Relationships", []):
            if rel["Type"] == "ROW":
                rows.append([cell_text(cid) for cid in rel["Ids"]])
        if rows:
            blocks.append(TextBlock("table", "\n".join(" | ".join(r) for r in rows)))
    return blocks


def _local_extract(file_bytes: bytes) -> list[TextBlock]:
    import pdfplumber

    blocks: list[TextBlock] = []
    with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
        text = "\n".join((p.extract_text() or "") for p in pdf.pages)
        if text.strip():
            blocks.append(TextBlock("paragraph", text))
        for page in pdf.pages:
            for table in page.extract_tables():
                rows = [" | ".join((cell or "").strip() for cell in r) for r in table]
                blocks.append(TextBlock("table", "\n".join(rows)))
    return blocks


def extract_document(document_id: str, key: str) -> list[TextBlock]:
    """Baixa o PDF do S3 e extrai blocos de texto/tabelas pelo provedor escolhido."""
    s = get_settings()
    raw = s3_client().get_object(Bucket=s.s3_bucket, Key=key)["Body"].read()

    provider = s.ocr_provider
    if provider == "auto":
        # Textract real só quando o endpoint é a AWS (None)
        provider = "textract" if s.aws_endpoint_url is None else "local"
    if provider == "textract":
        blocks = _textract_extract(raw)
        if not blocks:
            log.warning("Textract retornou vazio; usando fallback local para doc=%s", document_id)
            blocks = _local_extract(raw)
    else:
        blocks = _local_extract(raw)

    log.info("doc=%s extração concluída: %d blocos", document_id, len(blocks))
    return blocks
