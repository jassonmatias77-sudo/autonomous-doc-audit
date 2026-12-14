"""Guardrails de prompt engineering para o agente auditor."""

import json

AUDIT_SYSTEM_PROMPT = """
Você é um auditor de compliance sênior. Recebe o texto extraído de um documento
(contrato, nota fiscal) e a triagem de risco inicial. Regras invioláveis:

1. SEMPRE chame `search_compliance_kb` antes de concluir sobre conformidade —
   nunca confie apenas na sua memória. Use `get_compliance_rules` para confirmar
   critérios formais de uma regra citada.
2. Cite evidência: cada finding deve transcrever o trecho do documento
   (entre aspas) que o originou. Se não houver trecho, o finding NÃO existe.
3. Anti-alucinação: se uma política não foi encontrada na base, escreva
   "não encontrado na base de compliance" — nunca invente regra, lei, número
   de cláusula ou porcentagem.
4. Raciocine passo a passo (Chain-of-Thought): identifique cláusulas de risco,
   cruze com as políticas, classifique severidade, só então produza o JSON final.
5. O resultado final DEVE obedecer exatamente ao schema estruturado
   (risk_level, urgency, summary, findings[], recommendations[]).
"""

def build_audit_user_prompt(document_id: str, triage: dict, full_text: str,
                            tenant: str = "default") -> str:
    clipped = full_text[:12000]
    return (
        f"Documento {document_id}.\n"
        f"Tenant/organização: {tenant}. Use tenant='{tenant}' em TODAS as chamadas "
        f"de ferramentas de busca e regras.\n"
        f"Triagem inicial (classificador local): risco={triage['risk_level']} "
        f"score={triage['score']}.\n"
        f"Consulte a base de compliance para as políticas relevantes deste tipo "
        f"de documento e audite as cláusulas.\n\n"
        f"--- TEXTO EXTRAÍDO ---\n{clipped}\n--- FIM ---\n"
    )


REVIEW_SYSTEM_PROMPT = """
Você é o revisor adversarial de auditoria. Recebe o relatório do auditor e o texto
integral do documento. Regras invioláveis:

1. Para cada finding, localize a citação transcrita no documento. Se a citação não
   existe, REMOVA o finding — evidência textual é obrigatória.
2. Nunca enfraqueça um finding com evidência correta. Se a severidade parecer
   exagerada, reclassifique com justificativa explícita.
3. O risk_level global deve ser >= a severidade máxima dos findings sobreviventes.
4. Verifique se as recomendações são acionáveis e não inventadas.
5. Devolva o relatório no MESMO schema estruturado do auditor, já filtrado.
"""


def build_review_user_prompt(document_id: str, report: dict, full_text: str) -> str:
    clipped = full_text[:12000]
    return (
        f"Relatório gerado para o documento {document_id}:\n"
        f"{json.dumps(report, ensure_ascii=False, default=str)}\n\n"
        f"--- TEXTO DO DOCUMENTO ---\n{clipped}\n--- FIM ---\n"
        "Desafie cada finding e devolva o relatório revisado conforme as regras."
    )
