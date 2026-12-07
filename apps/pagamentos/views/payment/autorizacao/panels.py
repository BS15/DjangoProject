"""Paineis GET da etapa de autorizacao."""

from django.shortcuts import render
from django.views.decorators.http import require_GET

from apps.pagamentos import fluxo
from apps.pagamentos.domain_models import Processo
from apps.pagamentos.forms import PendenciaForm
from apps.pagamentos.ui import AUTORIZACAO
from apps.pagamentos.views.acesso_fluxo import pode_operar_tela, tela_de_painel
from commons.shared.query_tools import resolver_parametros_ordenacao
from commons.ui.fluxo import PROCESSO_PAGAMENTO, filtro_da_rota


@require_GET
@tela_de_painel("pagamentos:painel_autorizacao", "pagamentos.pode_autorizar_pagamento")
def painel_autorizacao_view(request):
    """Renderiza o painel de autorizacao com filas pendente e autorizada."""
    ordem, direcao, order_field = resolver_parametros_ordenacao(
        request,
        campos_permitidos=AUTORIZACAO.campos_ordenacao,
        default_ordem="id",
        default_direcao="desc",
    )

    processos = Processo.objects.filter(filtro_da_rota(PROCESSO_PAGAMENTO, "pagamentos:painel_autorizacao")).order_by(order_field, "-id")

    # Autorizados = estados de destino da ação "autorizar" (o que a configuração chamar assim).
    processos_autorizados = Processo.objects.filter(
        estado__in=fluxo.destinos("autorizar")
    ).order_by("data_vencimento", "id")

    context = {
        "spec": AUTORIZACAO,
        "processos": processos,
        "processos_autorizados": processos_autorizados,
        "pendencia_form": PendenciaForm(),
        "ordem": ordem,
        "direcao": direcao,
        "pode_interagir": pode_operar_tela(request.user, "pagamentos:painel_autorizacao", "pagamentos.pode_autorizar_pagamento"),
    }
    return render(request, "pagamentos/autorizacao.html", context)


__all__ = ["painel_autorizacao_view"]
