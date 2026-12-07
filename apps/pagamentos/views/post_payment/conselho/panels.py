"""Paineis GET da etapa de conselho fiscal."""

from django.shortcuts import render
from django.views.decorators.http import require_GET

from apps.pagamentos.domain_models import (
    Processo,
    ReuniaoConselho,
    ReuniaoConselhoStatus,
)
from apps.pagamentos.views.acesso_fluxo import pode_operar_tela, tela_de_painel
from commons.ui.fluxo import PROCESSO_PAGAMENTO, filtro_da_rota


@require_GET
@tela_de_painel("pagamentos:conselho_list", "pagamentos.pode_auditar_conselho")
def painel_conselho_view(request):
    """Exibe o painel do conselho com reunioes ativas e processos pendentes."""
    reunioes_ativas = ReuniaoConselho.objects.filter(
        status__in=[ReuniaoConselhoStatus.AGENDADA, ReuniaoConselhoStatus.EM_ANALISE]
    ).order_by("-numero")
    processos_sem_reuniao = Processo.objects.filter(
        filtro_da_rota(PROCESSO_PAGAMENTO, "pagamentos:conselho_list"),
        reuniao_conselho__isnull=True,
    ).order_by("data_pagamento")
    context = {
        "reunioes_ativas": reunioes_ativas,
        "processos_sem_reuniao": processos_sem_reuniao,
        "pode_interagir": pode_operar_tela(request.user, "pagamentos:conselho_list", "pagamentos.pode_auditar_conselho"),
    }
    return render(request, "pagamentos/conselho.html", context)


__all__ = ["painel_conselho_view"]
