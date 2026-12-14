"""Gera um contrato PDF sintético para o demo (usa fpdf2).

Run: python scripts/make_sample_pdf.py -> samples/contrato_demo.pdf
"""
from fpdf import FPDF

CONTRACT = """CONTRATO DE PRESTAÇÃO DE SERVIÇOS

CLÁUSULA 1 - OBJETO: Prestação de serviços de desenvolvimento de software.

CLÁUSULA 2 - PAGAMENTO: Pagamento antecipado de 100% do valor contratado,
sem carta de garantia, escrow ou aval da diretoria.

CLÁUSULA 3 - MULTA: Multa de 20% do valor total do contrato em caso de
descumprimento por qualquer das partes.

CLÁUSULA 4 - REVISÃO: Rescisão sem justa causa pela contratante, sem multa
e sem aviso prévio.

CLÁUSULA 5 - PROPRIEDADE INTELECTUAL: Cessão total de propriedade
intelectual do contratado, sem compensação adicional.

CLÁUSULA 6 - NÃO CONCORRÊNCIA: Proibição de concorrência por 5 anos em
todo o território nacional, sem contrapartida financeira.

CLÁUSULA 7 - DADOS: O contrato trata dados pessoais de clientes finais,
sem cláusula de tratamento, DPA e sem responsabilidade por incidentes.

CLÁUSULA 8 - FORO: Foro em Nova York, EUA, sem indicação da lei aplicável.
"""


def build(path: str = "samples/contrato_demo.pdf") -> str:
    pdf = FPDF()
    pdf.set_margins(15, 15, 15)
    pdf.add_page()
    pdf.set_font("helvetica", size=11)
    for line in CONTRACT.splitlines():
        pdf.multi_cell(165, 6, line)
    pdf.output(path)
    return path


if __name__ == "__main__":
    print(build())
