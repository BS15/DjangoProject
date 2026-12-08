"""Blocos de domínio do workflow ``valor_a_receber``.

Carregado por ``autodiscover_modules``. Quais blocos valem em cada transição está em
``workflows/valor_a_receber.yaml``; aqui só a regra.
"""

from __future__ import annotations

from django.utils import timezone

from apps.valores_receber.fluxo import (
    ACOES_VALOR_A_RECEBER,
    ROTA_LISTA,
    VALOR_A_RECEBER,
)
from commons.workflow.registro import guarda, registrar_uso

registrar_uso(VALOR_A_RECEBER, acoes=ACOES_VALOR_A_RECEBER, rotas={ROTA_LISTA})


def _brl(valor) -> str:
    return f"{valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


@guarda("devedor_definido", "O devedor (quem vai responder) está identificado.")
def devedor_definido(obj):
    if obj.devedor_id:
        return []
    return ["Identifique o devedor (o responsável) antes de notificar."]


@guarda("notificacao_anexada", "A notificação ao devedor está anexada, com data e prazo de defesa.")
def notificacao_anexada(obj):
    erros = []
    if not (obj.notificacao and obj.notificacao.name):
        erros.append("Anexe a notificação enviada ao devedor.")
    if not obj.notificado_em:
        erros.append("Informe a data da notificação.")
    if not obj.prazo_defesa:
        erros.append("Informe o prazo para a defesa.")
    elif obj.notificado_em and obj.prazo_defesa < obj.notificado_em:
        erros.append("O prazo para a defesa não pode ser anterior à notificação.")
    return erros


@guarda("defesa_anexada", "A defesa apresentada pelo devedor está anexada.")
def defesa_anexada(obj):
    erros = []
    if not (obj.defesa and obj.defesa.name):
        erros.append("Anexe a defesa apresentada pelo devedor.")
    if not obj.defesa_recebida_em:
        erros.append("Informe a data em que a defesa foi recebida.")
    return erros


@guarda(
    "defesa_apresentada_ou_prazo_vencido",
    "Há defesa juntada para decidir ou o prazo de defesa já venceu sem manifestação.",
)
def defesa_apresentada_ou_prazo_vencido(obj):
    if obj.defesa and obj.defesa.name:
        return []
    if obj.prazo_defesa and obj.prazo_defesa < timezone.localdate():
        return []
    prazo = obj.prazo_defesa.strftime("%d/%m/%Y") if obj.prazo_defesa else "não informado"
    return [f"O prazo de defesa ({prazo}) ainda está correndo: aguarde a defesa ou o fim do prazo."]


@guarda(
    "contraditorio_dispensavel",
    "A instalação permite cobrar irregularidade sem contraditório (VALORES_RECEBER_CONTRADITORIO_OBRIGATORIO desligada).",
)
def contraditorio_dispensavel(obj):
    from django.conf import settings

    if getattr(settings, "VALORES_RECEBER_CONTRADITORIO_OBRIGATORIO", False):
        return ["Nesta instalação o contraditório é obrigatório: notifique o devedor e aguarde a decisão sobre a defesa."]
    return []


@guarda("recebimentos_cobrem_valor", "A soma dos recebimentos cobre o valor a receber.")
def recebimentos_cobrem_valor(obj):
    falta = obj.saldo_a_receber
    if falta <= 0:
        return []
    return [f"Ainda faltam R$ {_brl(falta)} a receber."]


@guarda("sem_recebimentos", "Nenhum recebimento registrado (quem já pagou não tem o débito cancelado).")
def sem_recebimentos(obj):
    if obj.pk and obj.recebimentos.exists():
        return ["Há recebimentos registrados: o valor não pode ser cancelado."]
    return []
