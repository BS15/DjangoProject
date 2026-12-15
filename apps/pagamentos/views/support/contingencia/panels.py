"""Paineis de contingencia (GET views)."""

from django.contrib.auth.decorators import permission_required
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET

from apps.pagamentos import contingencias
from apps.pagamentos.domain_models import Contingencia
from apps.pagamentos.filters import ContingenciaFilter
from apps.pagamentos.views.support.contingencia.actions import (
    PERMISSOES_ANALISE_CONTINGENCIA,
)
from commons.shared.access_utils import any_permission_required
from commons.shared.query_tools import resolver_parametros_ordenacao


@require_GET
@any_permission_required(*PERMISSOES_ANALISE_CONTINGENCIA)
def painel_contingencias_view(request: HttpRequest) -> HttpResponse:
    """Contingências de processos e diárias, com a etapa da vez e o que o usuário pode fazer em cada uma."""
    queryset = Contingencia.objects.select_related("processo", "solicitante", "content_type")
    filterset = ContingenciaFilter(request.GET, queryset=queryset)
    ordem, direcao, order_field = resolver_parametros_ordenacao(
        request,
        campos_permitidos={
            "id": "id",
            "processo": "processo__id",
            "solicitante": "solicitante__username",
            "data_solicitacao": "data_solicitacao",
            "justificativa": "justificativa",
            "estado": "estado",
        },
        default_ordem="data_solicitacao",
        default_direcao="desc",
    )
    itens = list(filterset.qs.order_by(order_field, "-id"))
    for c in itens:
        etapa = contingencias.etapa_da_vez(c)
        c.etapa_da_vez_rotulo = c.workflow.definicao.transicoes[etapa].rotulo if etapa else ""
        c.cadeia_rotulos = contingencias.cadeia(c)
        c.pode_decidir = contingencias.pode_decidir(c, request.user)
        c.pode_encerrar = contingencias.pode_encerrar_correcao(c, request.user)
    return render(request, "pagamentos/painel_contingencias.html", {
        "filter": filterset,
        "contingencias": itens,
        "ordem": ordem,
        "direcao": direcao,
    })


@require_GET
@permission_required("pagamentos.operador_contas_a_pagar", raise_exception=True)
def add_contingencia_view(request: HttpRequest) -> HttpResponse:
    """Renderiza o formulario para abertura de contingencia."""
    processo_id = request.GET.get("processo_id", "")
    return render(request, "pagamentos/add_contingencia.html", {"processo_id_prefill": processo_id})


__all__ = [
    "add_contingencia_view",
    "painel_contingencias_view",
]
