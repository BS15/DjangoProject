"""Cores de badge por status.

A cor vem da definição de workflow (``cor`` do estado com aquele rótulo, ver
``commons/ui/fluxo.py``). Status que nenhuma definição descreve ainda (verbas, suprimentos,
retenções) caem nas regras por palavra-chave abaixo.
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
    "primary": "bg-primary",
    "dark": "bg-dark",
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
    rotulo_estado = getattr(obj, "rotulo_estado", None)  # entidades no motor de workflow
    if rotulo_estado:
        return str(rotulo_estado)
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
    from commons.ui.fluxo import cor_por_rotulo

    cor = cor_por_rotulo(rotulo)
    if cor in CLASSES_BADGE:
        return cor
    texto = normalize_text(rotulo or "")
    for palavras, cor in REGRAS_COR:
        if any(palavra in texto for palavra in palavras):
            return cor
    return "secondary"
