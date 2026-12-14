from app.ocr.chunking import chunk_document
from app.ocr.extractor import TextBlock


def test_chunk_preserva_tabela_como_chunk_unico():
    tabela = TextBlock("table", "Qtd | Desc | Valor\n1 | Serviço | 1000")
    chunks = chunk_document("doc1", [tabela])
    assert len(chunks) == 1
    assert chunks[0].kind == "table"


def test_chunk_detecta_clausula_e_limita_palavras():
    long_para = "CLÁUSULA 12 — " + "palavra " * 600
    chunks = chunk_document("doc1", [TextBlock("paragraph", long_para)])
    assert len(chunks) >= 2
    assert chunks[0].section_hint.lower().startswith("cláusula")
    assert all(len(c.text.split()) <= 350 for c in chunks)


def test_chunk_sobreposicao_continua():
    long_para = " ".join(f"palavra{i}" for i in range(800))
    chunks = chunk_document("doc1", [TextBlock("paragraph", long_para)])
    # sobreposição: última palavras do chunk 0 aparecem no início do chunk 1
    tail = chunks[0].text.split()[-40:]
    head = chunks[1].text.split()[:40]
    assert tail == head
