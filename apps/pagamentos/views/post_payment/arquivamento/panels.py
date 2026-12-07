"""Paineis GET da etapa de arquivamento."""

from django.shortcuts import render
from django.views.decorators.http import require_GET

from apps.pagamentos import fluxo
from apps.pagamentos.domain_models import Processo
from apps.pagamentos.filters import ArquivamentoFilter
from apps.pagamentos.ui import ARQUIVADOS, ARQUIVAMENTO_PENDENTES
from apps.pagamentos.views.acesso_fluxo import pode_operar_tela, tela_de_painel
from apps.pagamentos.views.shared import apply_filterset
from commons.shared.query_tools import resolver_parametros_ordenacao
from commons.ui.fluxo import PROCESSO_PAGAMENTO, filtro_da_rota


@require_GET
@tela_de_painel("pagamentos:arquivamento_list", "pagamentos.pode_arquivar")
def painel_arquivamento_view(request):
    """Exibe painel de arquivamento com pendentes e historico arquivado."""
    processos_pendentes = Processo.objects.filter(filtro_da_rota(PROCESSO_PAGAMENTO, "pagamentos:arquivamento_list")).select_related("credor").order_by("data_pagamento")

    arquivados_qs = Processo.objects.filter(estado__in=fluxo.destinos("arquivar"))

    arquivamento_filtro = apply_filterset(request, ArquivamentoFilter, arquivados_qs)
    ordem, direcao, order_field = resolver_parametros_ordenacao(
        request,
        campos_permitidos=ARQUIVADOS.campos_ordenacao,
        default_ordem="id",
        default_direcao="desc",
    )
    processos_arquivados = arquivamento_filtro.qs.order_by(order_field, "-id")

    return render(
        request,
        "pagamentos/arquivamento.html",
        {
            "spec": ARQUIVADOS,
            "spec_pendentes": ARQUIVAMENTO_PENDENTES,
            "processos_pendentes": processos_pendentes,
            "processos_arquivados": processos_arquivados,
            "processos_arquivados_count": processos_arquivados.count(),
            "filter": arquivamento_filtro,
            "arquivamento_filtro": arquivamento_filtro,
            "ordem": ordem,
            "direcao": direcao,
            "pode_interagir": pode_operar_tela(request.user, "pagamentos:arquivamento_list", "pagamentos.pode_arquivar"),
        },
    )


__all__ = ["painel_arquivamento_view"]
