"""Paineis GET da etapa de conferencia."""

from django.db.models import Exists, OuterRef
from django.shortcuts import render
from django.views.decorators.http import require_GET

from apps.pagamentos import contingencias
from apps.pagamentos.domain_models import Contingencia, Processo
from apps.pagamentos.ui import CONFERENCIA
from apps.pagamentos.views.acesso_fluxo import pode_operar_tela, tela_de_painel
from apps.retencoes import fluxo as fluxo_retencao
from apps.retencoes.models import RetencaoImposto
from commons.shared.query_tools import (
    aplicar_filtro_por_opcao,
    resolver_parametros_ordenacao,
)
from commons.shared.text_tools import normalize_choice
from commons.ui.fluxo import PROCESSO_PAGAMENTO, filtro_da_rota


@require_GET
@tela_de_painel("pagamentos:conferencia_list", "pagamentos.operador_contas_a_pagar")
def painel_conferencia_view(request):
    """Exibe o painel de conferencia de processos pagos."""
    processos_pagos = Processo.objects.filter(filtro_da_rota(PROCESSO_PAGAMENTO, "pagamentos:conferencia_list")).annotate(
        tem_pendencia=Exists(contingencias.ativas(Contingencia.objects.filter(processo=OuterRef("pk")))),
        tem_retencao=Exists(
            RetencaoImposto.objects.filter(nota_fiscal__processo=OuterRef("pk")).exclude(
                estado__in=fluxo_retencao.estados_com_etiqueta(fluxo_retencao.RECOLHIDA)
            )
        ),
    )

    filtro = normalize_choice(
        request.GET.get("filtro", ""),
        {"com_pendencia", "com_retencao", "com_ambos", "sem_pendencias"},
    )
    processos_pagos = aplicar_filtro_por_opcao(
        processos_pagos,
        filtro,
        {
            "com_pendencia": {"tem_pendencia": True},
            "com_retencao": {"tem_retencao": True},
            "com_ambos": {"tem_pendencia": True, "tem_retencao": True},
            "sem_pendencias": {"tem_pendencia": False, "tem_retencao": False},
        },
    )

    ordem, direcao, order_field = resolver_parametros_ordenacao(
        request,
        campos_permitidos=CONFERENCIA.campos_ordenacao,
        default_ordem="data_pagamento",
        default_direcao="asc",
    )
    processos_pagos = processos_pagos.order_by(order_field, "id")

    context = {
        "spec": CONFERENCIA,
        "processos": processos_pagos,
        "ordem": ordem,
        "direcao": direcao,
        "pode_interagir": pode_operar_tela(request.user, "pagamentos:conferencia_list", "pagamentos.operador_contas_a_pagar"),
        "filtro_ativo": filtro,
    }
    return render(request, "pagamentos/conferencia.html", context)


__all__ = ["painel_conferencia_view"]
