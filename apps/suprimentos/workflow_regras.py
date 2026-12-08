"""Blocos de domínio dos workflows ``suprimento_fundos`` e ``prestacao_suprimento``.

Carregado por ``autodiscover_modules``. Quais blocos valem em cada transição está em
``workflows/suprimento_fundos.yaml`` e ``workflows/prestacao_suprimento.yaml``; aqui só a regra.
"""

from __future__ import annotations

import logging

from django.core.files.base import ContentFile
from django.utils import timezone

from apps.suprimentos.fluxo import (
    ACOES_PRESTACAO,
    ACOES_SUPRIMENTO,
    PRESTACAO_SUPRIMENTO,
    ROTA_REVISAO_PRESTACOES,
    SUPRIMENTO_FUNDOS,
)
from commons.workflow.registro import efeito, guarda, registrar_uso

logger = logging.getLogger(__name__)

registrar_uso(SUPRIMENTO_FUNDOS, acoes=ACOES_SUPRIMENTO)
registrar_uso(PRESTACAO_SUPRIMENTO, acoes=ACOES_PRESTACAO, rotas={ROTA_REVISAO_PRESTACOES})


@guarda("termo_fidedignidade_assinado", "O suprido aceitou o termo de fidedignidade da prestação.")
def termo_fidedignidade_assinado(obj):
    if obj.termo_fidedignidade_assinado:
        return []
    return ["Aceite o termo de fidedignidade para enviar a prestação de contas."]


@guarda(
    "saldo_suprimento_comprovado",
    "Com saldo remanescente, a prestação tem o comprovante de devolução do saldo anexado.",
)
def saldo_suprimento_comprovado(obj):
    prestacao = obj
    if prestacao.suprimento.saldo_remanescente <= 0:
        return []
    if prestacao.comprovante_devolucao and prestacao.comprovante_devolucao.name:
        return []
    return ["O comprovante de devolução do saldo remanescente é obrigatório."]


@guarda("processo_do_suprimento_pago", "O processo de pagamento do suprimento já foi pago (estado selado).")
def processo_do_suprimento_pago(obj):
    from apps.pagamentos.fluxo import esta_selado

    processo = obj.suprimento.processo
    if processo is not None and esta_selado(processo):
        return []
    return [(
        "O processo do suprimento ainda não foi pago: a prestação de contas só é aprovada depois "
        "do crédito do numerário (processo pago, em conferência)."
    )]


@efeito(
    "registrar_devolucao_saldo_suprimento",
    "Registra no processo a devolução do saldo remanescente, com o comprovante da prestação.",
)
def registrar_devolucao_saldo_suprimento(obj, *, contexto):
    from apps.pagamentos.models import Devolucao

    prestacao = obj
    suprimento = prestacao.suprimento
    saldo = suprimento.saldo_remanescente
    if saldo <= 0:
        return
    with prestacao.comprovante_devolucao.open("rb") as arquivo:
        conteudo = arquivo.read()
    nome = prestacao.comprovante_devolucao.name.rsplit("/", 1)[-1] or f"comprovante_saldo_suprimento_{suprimento.pk}.pdf"
    Devolucao.objects.create(
        processo=suprimento.processo,
        valor_devolvido=saldo,
        data_devolucao=prestacao.data_devolucao or timezone.now().date(),
        motivo=(
            f"Devolução automática de saldo remanescente do suprimento #{suprimento.pk}. "
            f"Valor gasto: R$ {suprimento.valor_gasto}. "
            f"Saldo devolvido: R$ {saldo}."
        ),
        comprovante=ContentFile(conteudo, name=nome),
    )
    logger.info(
        "mutation=auto_devolucao_suprimento suprimento_id=%s processo_id=%s valor=%s user_id=%s",
        suprimento.pk, suprimento.processo_id, saldo, getattr(contexto.usuario, "pk", None),
    )


@efeito("encerrar_suprimento", "Prestação aprovada: o suprimento passa a encerrado (transição automática).")
def encerrar_suprimento(obj, *, contexto):
    suprimento = obj.suprimento
    suprimento.transicionar("encerrar", contexto.usuario, automatica=True)
