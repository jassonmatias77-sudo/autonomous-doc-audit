"""Chunking ciente de cláusulas, com sobreposição e preservação de tabelas."""
import re
import uuid
from dataclasses import dataclass, field

from app.ocr.extractor import TextBlock

# Limite por chunk (~350 palavras) com janela de sobreposição.
MAX_WORDS = 350
OVERLAP_WORDS = 40

_CLAUSE_RE = re.compile(r"(cl[aá]usula|clause|item|par[aá]grafo|se[cç][aã]o)\s*[\d.ivx]+", re.IGNORECASE)


@dataclass
class Chunk:
    doc_id: str
    text: str
    kind: str  # paragraph | table
    section_hint: str = ""
    point_id: str = field(default_factory=lambda: uuid.uuid4().hex)


def _split_paragraph(text: str) -> list[str]:
    parts = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    out: list[str] = []
    for p in parts:
        words = p.split()
        if len(words) <= MAX_WORDS:
            out.append(p)
        else:
            step = MAX_WORDS - OVERLAP_WORDS
            for i in range(0, len(words), step):
                window = " ".join(words[i:i + MAX_WORDS])
                if window:
                    out.append(window)
                if i + MAX_WORDS >= len(words):
                    break
    return out


def chunk_document(doc_id: str, blocks: list[TextBlock]) -> list[Chunk]:
    chunks: list[Chunk] = []
    for block in blocks:
        if block.kind == "table":
            chunks.append(Chunk(doc_id=doc_id, text=block.text, kind="table"))
            continue
        for para in _split_paragraph(block.text):
            m = _CLAUSE_RE.search(para)
            hint = m.group(0) if m else ""
            chunks.append(Chunk(doc_id=doc_id, text=para, kind="paragraph", section_hint=hint))
    return chunks
