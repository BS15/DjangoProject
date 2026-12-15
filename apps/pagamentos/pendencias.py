"""Pendências do processo sobre o motor de workflow (``workflows/pendencia.yaml``).

As telas chamam as transições pela ``acao`` e contam pendências em aberto pela etiqueta ``aberta``;
nenhum código de estado fica fixo aqui.
"""

from __future__ import annotations

from django.db import transaction

from commons.workflow import consultas
from commons.workflow.excecoes import TransicaoBloqueada

PENDENCIA = "pendencia"

ABERTA = "aberta"  # etiqueta: pendência em aberto

ACAO_RESOLVER = "resolver"
ACAO_DISPENSAR = "dispensar"
ACAO_BAIXAR = "baixar"  # automática
ACOES_PENDENCIA = {ACAO_RESOLVER, ACAO_DISPENSAR, ACAO_BAIXAR}

TIPO_ATESTE = "ATESTE DE LIQUIDAÇÃO"


def estados_abertos() -> tuple[str, ...]:
    return consultas.estados_com_etiqueta(PENDENCIA, ABERTA)


def escolhas_de_estado() -> list[tuple[str, str]]:
    return consultas.escolhas_de_estado(PENDENCIA)


def abertas(queryset):
    """Filtra as pendências em aberto de um queryset."""
    return queryset.filter(estado__in=estados_abertos())


def abrir_pendencia(processo, tipo, descricao: str = "", usuario=None):
    """Cria a pendência no estado inicial, com o autor na trilha."""
    from apps.pagamentos.domain_models import PendenciaProcessual

    pendencia = PendenciaProcessual(processo=processo, tipo=tipo, descricao=descricao)
    pendencia._usuario_workflow = usuario
    pendencia.save()
    return pendencia


def executar_em_lote(pendencias, acao: str, usuario, justificativa: str = ""):
    """Executa ``acao`` em cada pendência; devolve ``(feitas, recusas)`` com as mensagens do motor.

    Cada pendência tem sua transação: a recusa de uma não desfaz as demais.
    """
    feitas, recusas = [], {}
    for pendencia in pendencias:
        try:
            with transaction.atomic():
                pendencia.transicionar(acao, usuario, justificativa=justificativa)
            feitas.append(pendencia)
        except TransicaoBloqueada as exc:
            recusas[pendencia.pk] = exc.erros
    return feitas, recusas


def sincronizar_pendencia_ateste(processo, tipo_ateste, usuario=None):
    """Abre a pendência de ateste se há nota sem ateste; dá baixa automática quando não há mais."""
    abertas_ateste = list(abertas(processo.pendencias.filter(tipo=tipo_ateste)))
    falta_ateste = processo.notas_fiscais.filter(atestada=False).exists()
    if falta_ateste and not abertas_ateste:
        abrir_pendencia(processo, tipo_ateste, "DOCUMENTO PENDENTE DE ATESTE DE FISCAL DE CONTRATO", usuario)
    elif not falta_ateste:
        for pendencia in abertas_ateste:
            pendencia.transicionar(ACAO_BAIXAR, usuario, justificativa="Todas as notas atestadas.", automatica=True)
