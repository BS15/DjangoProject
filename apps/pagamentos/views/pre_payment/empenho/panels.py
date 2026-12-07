"""Paineis GET da etapa de empenho."""

from django.shortcuts import render
from django.views.decorators.http import require_GET

from apps.pagamentos.domain_models import Processo
from apps.pagamentos.filters import AEmpenharFilter
from apps.pagamentos.views.acesso_fluxo import tela_de_painel
from apps.pagamentos.views.shared import apply_filterset
from commons.shared.query_tools import obter_campo_ordenacao
from commons.ui.fluxo import PROCESSO_PAGAMENTO, filtro_da_rota


@require_GET
@tela_de_painel("pagamentos:a_empenhar_list", "pagamentos.operador_contas_a_pagar")
def a_empenhar_view(request):
    """Exibe a fila filtravel/ordenavel dos processos pendentes de empenho."""
    order_field = obter_campo_ordenacao(
        request,
        campos_permitidos={
            "id": "id",
            "credor": "credor__nome",
            "valor_liquido": "valor_liquido",
            "data_vencimento": "data_vencimento",
            "tipo_pagamento": "tipo_pagamento__tipo_pagamento",
        },
        default_ordem="data_vencimento",
        default_direcao="asc",
    )

    processos_base = Processo.objects.filter(filtro_da_rota(PROCESSO_PAGAMENTO, "pagamentos:a_empenhar_list")).select_related(
        "credor", "tipo_pagamento"
    )
    meu_filtro = apply_filterset(request, AEmpenharFilter, processos_base)

    context = {
        "processos": meu_filtro.qs.order_by(order_field, "-id"),
        "filter": meu_filtro,
        "meu_filtro": meu_filtro,
        "ordem": request.GET.get("ordem", "data_vencimento"),
        "direcao": request.GET.get("direcao", "asc"),
        "pode_interagir": True,
    }
    return render(request, "pagamentos/a_empenhar.html", context)


__all__ = ["a_empenhar_view"]
