"""Serviços canônicos para ações em lote no fluxo de pagamentos."""

from django.core.exceptions import ValidationError
from django.db import transaction

from apps.pagamentos.domain_models import Processo
from commons.workflow.api import get_workflow


def obter_processos_elegiveis(*, ids, transicao):
    """Processos selecionados que estão num estado de origem da transição."""
    origens = get_workflow(Processo).definicao.transicoes[transicao].origens
    return Processo.objects.filter(id__in=ids, estado__in=origens)


def executar_transicao_em_lote(ids, transicao, usuario, queryset_base=None):
    """Executa a transição em cada processo, com papel, guardas, efeitos e trilha do motor.

    Tudo ou nada: se o motor recusar algum processo, nenhum muda e o ``ValidationError`` é
    relançado com o número do processo recusado.
    """
    processos = queryset_base if queryset_base is not None else Processo.objects.filter(id__in=ids)

    total_atualizados = 0
    with transaction.atomic():
        for processo in processos:
            try:
                processo.transicionar(transicao, usuario)
            except ValidationError as exc:
                raise ValidationError([f"Processo #{processo.pk}: {msg}" for msg in exc.messages]) from exc
            total_atualizados += 1

    return total_atualizados


__all__ = [
    "executar_transicao_em_lote",
    "obter_processos_elegiveis",
]
