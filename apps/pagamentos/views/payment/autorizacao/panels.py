"""Paineis GET da etapa de autorizacao."""

from django.contrib.auth.decorators import permission_required
from django.shortcuts import render
from django.views.decorators.http import require_GET

from apps.pagamentos.domain_models import Processo, ProcessoStatus
from apps.pagamentos.forms import PendenciaForm
from apps.pagamentos.ui import AUTORIZACAO
from commons.shared.query_tools import resolver_parametros_ordenacao
from commons.ui.fluxo import PROCESSO_PAGAMENTO, filtro_painel


@require_GET
@permission_required("pagamentos.pode_autorizar_pagamento", raise_exception=True)
def painel_autorizacao_view(request):
    """Renderiza o painel de autorizacao com filas pendente e autorizada."""
    ordem, direcao, order_field = resolver_parametros_ordenacao(
        request,
        campos_permitidos=AUTORIZACAO.campos_ordenacao,
        default_ordem="id",
        default_direcao="desc",
    )

    processos = Processo.objects.filter(filtro_painel(PROCESSO_PAGAMENTO, "autorizacao")).order_by(order_field, "-id")

    processos_autorizados = Processo.objects.filter(
        status__opcao_status__iexact=ProcessoStatus.A_PAGAR_AUTORIZADO
    ).order_by("data_vencimento", "id")

    context = {
        "spec": AUTORIZACAO,
        "processos": processos,
        "processos_autorizados": processos_autorizados,
        "pendencia_form": PendenciaForm(),
        "ordem": ordem,
        "direcao": direcao,
        "pode_interagir": request.user.has_perm("pagamentos.pode_autorizar_pagamento"),
    }
    return render(request, "pagamentos/autorizacao.html", context)


__all__ = ["painel_autorizacao_view"]
