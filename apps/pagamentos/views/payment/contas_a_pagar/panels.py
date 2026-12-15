"""Paineis GET da etapa de contas a pagar."""

from django.db.models import Exists, OuterRef
from django.shortcuts import render
from django.views.decorators.http import require_GET

from apps.pagamentos import pendencias
from apps.pagamentos.domain_models import (
    PendenciaProcessual,
    Processo,
)
from apps.pagamentos.ui import CONTAS_A_PAGAR
from apps.pagamentos.views.acesso_fluxo import tela_de_painel
from apps.pagamentos.views.helpers import (
    _aplicar_filtros_contas_a_pagar,
    _gerar_agrupamentos_contas_a_pagar,
)
from apps.retencoes.models import RetencaoImposto
from commons.shared.query_tools import obter_campo_ordenacao
from commons.ui.fluxo import PROCESSO_PAGAMENTO, filtro_da_rota


@require_GET
@tela_de_painel("pagamentos:contas_a_pagar_list", "pagamentos.operador_contas_a_pagar")
def contas_a_pagar(request):
    """Renderiza a fila de contas a pagar com facetas, filtros e ordenacao."""
    processos_base = Processo.objects.filter(filtro_da_rota(PROCESSO_PAGAMENTO, "pagamentos:contas_a_pagar_list"))
    agrupamentos = _gerar_agrupamentos_contas_a_pagar(processos_base)

    data_selecionada = request.GET.get("data")
    forma_selecionada = request.GET.get("forma")
    status_selecionado = request.GET.get("status")
    conta_selecionada = request.GET.get("conta")
    ordem = request.GET.get("ordem", "id")
    direcao = request.GET.get("direcao", "asc")

    order_field = obter_campo_ordenacao(
        request,
        campos_permitidos=CONTAS_A_PAGAR.campos_ordenacao,
        default_ordem="id",
        default_direcao="asc",
    )

    qs_filtrada = _aplicar_filtros_contas_a_pagar(processos_base, request.GET)

    lista_processos = qs_filtrada.annotate(
        has_pendencias=Exists(pendencias.abertas(PendenciaProcessual.objects.filter(processo=OuterRef("pk")))),
        has_retencoes=Exists(RetencaoImposto.objects.filter(nota_fiscal__processo=OuterRef("pk"))),
    ).select_related("credor", "tipo_pagamento").order_by(order_field)

    context = {
        **agrupamentos,
        "spec": CONTAS_A_PAGAR,
        "lista_processos": lista_processos,
        "data_selecionada": data_selecionada,
        "forma_selecionada": forma_selecionada,
        "status_selecionado": status_selecionado,
        "conta_selecionada": conta_selecionada,
        "ordem": ordem,
        "direcao": direcao,
        "pode_interagir": True,
    }

    return render(request, "pagamentos/contas_a_pagar.html", context)


__all__ = ["contas_a_pagar"]
