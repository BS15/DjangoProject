"""Cores de badge por status.

Enquanto os status não vêm do motor de workflow (``Estado.cor``), a cor é inferida por palavras do
rótulo. Quando o motor estiver ativo, ``cor_do_status`` passa a ler a definição e este mapa vira o
fallback.
"""

from commons.shared.text_tools import normalize_text

# Ordem importa: a primeira regra que casar vence.
REGRAS_COR = (
    (("CANCELAD", "ANULAD", "RECUSAD", "REJEITAD", "DEVOLVID"), "danger"),
    (("RASCUNHO", "EM ABERTO"), "secondary"),
    (("PENDENTE", "AGUARDANDO", "SOLICITADA", "ABERTA"), "warning"),
    (("LANCADO", "CONFERENCIA", "CONTABILIZ", "CONSELHO", "ANALISE", "REVISAO"), "info"),
    (("AUTORIZAD", "APROVAD", "REVISADA", "PAGO", "PAGA", "ARQUIVAD", "ENCERRAD", "RECOLHIDA"), "success"),
)

CLASSES_BADGE = {
    "danger": "bg-danger",
    "secondary": "bg-secondary",
    "warning": "bg-warning text-dark",
    "info": "bg-info text-dark",
    "success": "bg-success",
}


def rotulo_do_status(obj) -> str:
    """Extrai o rótulo de status de um objeto, de um FK de status ou de um texto."""
    if obj is None:
        return ""
    if isinstance(obj, str):
        return obj
    status = getattr(obj, "status", obj)
    if status is None:
        return ""
    if isinstance(status, str):
        return status
    for atributo in ("opcao_status", "status_choice"):
        valor = getattr(status, atributo, None)
        if valor:
            return str(valor)
    return str(status)


def cor_do_status(rotulo: str) -> str:
    texto = normalize_text(rotulo or "")
    for palavras, cor in REGRAS_COR:
        if any(palavra in texto for palavra in palavras):
            return cor
    return "secondary"
