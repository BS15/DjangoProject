"""Hooks de integração entre suprimentos de fundos e Processo."""

import logging

logger = logging.getLogger(__name__)


# O suprimento é creditado no cartão de pagamento do suprido; a ``taxa_saque`` cobre o saque
# em espécie, por isso o valor bruto do processo é ``valor_liquido + taxa_saque``.
FORMA_PAGAMENTO_SUPRIMENTO = "CARTÃO PRÉ-PAGO"
TIPO_PAGAMENTO_SUPRIMENTO = "SUPRIMENTO DE FUNDOS"


def criar_processo_para_suprimento(suprimento, detalhamento):
    """Cria processo de pagamento para suprimento de fundos em transação atômica."""
    from django.db import transaction

    from apps.pagamentos.models import (
        FormasDePagamento,
        Processo,
        StatusChoicesProcesso,
        TiposDePagamento,
    )

    with transaction.atomic():
        status_padrao, _ = StatusChoicesProcesso.objects.get_or_create(
            opcao_status__iexact="A EMPENHAR",
            defaults={"opcao_status": "A EMPENHAR"},
        )
        tipo_pagamento_suprimento, _ = TiposDePagamento.objects.get_or_create(
            tipo_pagamento__iexact=TIPO_PAGAMENTO_SUPRIMENTO,
            defaults={"tipo_pagamento": TIPO_PAGAMENTO_SUPRIMENTO},
        )
        forma_pagamento_suprimento, _ = FormasDePagamento.objects.get_or_create(
            forma_pagamento__iexact=FORMA_PAGAMENTO_SUPRIMENTO,
            defaults={"forma_pagamento": FORMA_PAGAMENTO_SUPRIMENTO},
        )

        novo_processo = Processo.objects.create(
            credor=suprimento.suprido,
            valor_bruto=suprimento.valor_liquido + suprimento.taxa_saque,
            valor_liquido=suprimento.valor_liquido,
            detalhamento=detalhamento,
            status=status_padrao,
            tipo_pagamento=tipo_pagamento_suprimento,
            forma_pagamento=forma_pagamento_suprimento,
        )

        suprimento.processo = novo_processo
        suprimento.save(update_fields=["processo"])

    logger.info("mutation=criar_processo_suprimento suprimento_id=%s processo_id=%s", suprimento.pk, novo_processo.pk)
    return novo_processo


def gerar_documentos_relacionados_por_transicao(processo, status_anterior, novo_status):
    """Hook de integração para documentos automáticos de suprimento.

    Mantido para compatibilidade com o orquestrador canônico do fluxo.
    No estado atual do domínio, suprimentos não geram anexos adicionais a partir
    dessas transições genéricas do Processo.
    """
    return None


def sincronizar_relacoes_apos_transicao(processo, status_anterior, novo_status, usuario=None):
    """Hook de sincronização pós-transição para suprimentos vinculados.

    Mantido para compatibilidade com o orquestrador canônico do fluxo.
    As mudanças de estado específicas de suprimento são tratadas no próprio
    domínio de suprimentos; portanto, esta integração é atualmente neutra.
    """
    return None
