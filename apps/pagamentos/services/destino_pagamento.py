"""Destino do pagamento (código de barras, chave PIX ou conta) e seu congelamento na autorização.

O ordenador autoriza o pagamento a um destino; o lançamento precisa ir para esse mesmo destino. O
efeito ``congelar_destino_pagamento`` (transição ``autorizar``) grava o destino em
``Processo.destino_autorizado``; a guarda ``destino_igual_ao_autorizado`` (transição ``lancar``)
recusa o lançamento quando o cadastro mudou depois da autorização. Mudar o destino exige nova
autorização (recusar e reenviar).
"""

from django.utils import timezone

from apps.pagamentos.domain_models import Boleto_Bancario
from commons.shared.text_tools import normalize_text

TIPO_PAGAMENTO_GERENCIADOR_BOLETO = "GERENCIADOR/BOLETO BANCARIO"


def _processo_usa_fluxo_boleto(processo) -> bool:
    """Identifica processos cuja operação de pagamento depende de código de barras."""
    tipo_pagamento_normalizado = normalize_text(processo.tipo_pagamento.tipo_pagamento) if processo.tipo_pagamento else ""
    forma_normalizada = normalize_text(processo.forma_pagamento.forma_pagamento) if processo.forma_pagamento else ""
    return (
        tipo_pagamento_normalizado == TIPO_PAGAMENTO_GERENCIADOR_BOLETO
        or "BOLETO" in forma_normalizada
        or "GERENCIADOR" in forma_normalizada
    )


def get_detalhes_pagamento(processo):
    """Produz resumo do meio de pagamento para exibição em interface.

    Recebe uma instância de Processo já com select_related em
    forma_pagamento, conta e credor e devolve um dicionário pronto
    para serialização em JSON.
    """
    forma = processo.forma_pagamento.forma_pagamento.lower() if processo.forma_pagamento else ""
    detalhe_tipo = "Não Especificado"
    detalhe_valor = "Verifique o processo"
    codigos_barras = None

    if _processo_usa_fluxo_boleto(processo):
        detalhe_tipo = "Código de Barras"
        codigos_barras = list(
            Boleto_Bancario.objects.filter(processo=processo, codigo_barras__isnull=False)
            .exclude(codigo_barras="")
            .values_list("codigo_barras", flat=True)
        )
        detalhe_valor = codigos_barras[0] if codigos_barras else "Não preenchido"
    elif "pix" in forma:
        detalhe_tipo = "Chave PIX"
        detalhe_valor = (
            processo.credor.chave_pix
            if (processo.credor and processo.credor.chave_pix)
            else "Credor sem PIX cadastrado"
        )
    elif "transfer" in forma or "ted" in forma:
        detalhe_tipo = "Conta Bancária"
        if processo.conta:
            detalhe_valor = (
                f"Banco: {processo.conta.banco} | "
                f"Ag: {processo.conta.agencia} | "
                f"CC: {processo.conta.conta}"
            )
        else:
            detalhe_valor = "Nenhuma conta vinculada"

    return {
        "tipo_formatado": detalhe_tipo,
        "valor_formatado": detalhe_valor,
        "codigos_barras": codigos_barras,
    }


def destino_atual(processo) -> dict:
    """Destino que o lançamento usaria agora, com o credor (comparável com o congelado)."""
    detalhes = get_detalhes_pagamento(processo)
    credor = processo.credor
    return {
        "forma": processo.forma_pagamento.forma_pagamento if processo.forma_pagamento else "",
        "tipo": detalhes["tipo_formatado"],
        "valor": detalhes["valor_formatado"],
        "codigos_barras": list(detalhes["codigos_barras"] or []),
        "credor_id": credor.pk if credor else None,
        "credor_cpf_cnpj": (credor.cpf_cnpj or "") if credor else "",
    }


def congelar_destino(processo, usuario=None) -> dict:
    destino = destino_atual(processo)
    processo.destino_autorizado = destino
    processo.destino_autorizado_em = timezone.now()
    processo.save(update_fields=["destino_autorizado", "destino_autorizado_em"])
    return destino


def divergencias_do_destino(processo) -> list[str]:
    """Campos do destino que mudaram desde a autorização (vazio = igual ou nada congelado)."""
    congelado = processo.destino_autorizado
    if not congelado:
        return []
    atual = destino_atual(processo)
    rotulos = {
        "forma": "forma de pagamento", "tipo": "meio de pagamento", "valor": "destino (chave PIX/conta/código)",
        "codigos_barras": "códigos de barras", "credor_id": "credor", "credor_cpf_cnpj": "CPF/CNPJ do credor",
    }
    return [rotulo for campo, rotulo in rotulos.items() if congelado.get(campo) != atual.get(campo)]


__all__ = [
    "TIPO_PAGAMENTO_GERENCIADOR_BOLETO", "congelar_destino", "destino_atual", "divergencias_do_destino",
    "get_detalhes_pagamento",
]
