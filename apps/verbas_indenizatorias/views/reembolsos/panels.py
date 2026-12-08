"""Panels (GET-only) do domínio de reembolsos de combustível."""

from django.contrib.auth.decorators import login_required, permission_required
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_GET

from apps.pagamentos.services.cancelamentos import verba_esta_paga
from apps.pagamentos.views.shared import render_filtered_list
from apps.verbas_indenizatorias.constants import EstadoVerba
from apps.verbas_indenizatorias.filters import ReembolsoFilter
from apps.verbas_indenizatorias.forms import (
    CalculoReembolsoForm,
    ReembolsoForm,
    TrechoReembolsoFormSet,
)
from apps.verbas_indenizatorias.models import ReembolsoCombustivel
from apps.verbas_indenizatorias.ui import REEMBOLSOS

from ..diarias.access import _pode_editar_solicitacao, _pode_ver_diaria
from ..shared.registry import _get_tipos_documento_verbas

# Até a revisão operacional, o contas a pagar ajusta trechos e cálculo do reembolso.
ESTADOS_REEMBOLSO_AJUSTAVEIS = (EstadoVerba.RASCUNHO, EstadoVerba.SOLICITADA, EstadoVerba.APROVADA)


def _e_gestor_de_reembolsos(user):
    return user.has_perm("verbas_indenizatorias.pode_gerenciar_reembolsos")


def reembolso_ajustavel(reembolso):
    from commons.shared.processo_guards import is_processo_selado

    return reembolso.estado in ESTADOS_REEMBOLSO_AJUSTAVEIS and not is_processo_selado(reembolso.processo)


def pode_editar_trechos_reembolso(user, reembolso):
    """Gestão de reembolsos até a revisão; quem pediu, enquanto o reembolso e a diária são rascunho."""
    if not reembolso_ajustavel(reembolso):
        return False
    if _e_gestor_de_reembolsos(user):
        return True
    return reembolso.estado == EstadoVerba.RASCUNHO and _pode_editar_solicitacao(user, reembolso.diaria)


def pode_ver_reembolso(user, reembolso):
    return _e_gestor_de_reembolsos(user) or _pode_ver_diaria(user, reembolso.diaria)


@permission_required("verbas_indenizatorias.pode_visualizar_verbas", raise_exception=True)
def reembolsos_list_view(request):
    """Renderiza lista paginada e filtrada de reembolsos de combustível."""
    queryset = ReembolsoCombustivel.objects.select_related("beneficiario", "processo").order_by("-id")
    return render_filtered_list(
        request,
        queryset=queryset,
        filter_class=ReembolsoFilter,
        template_name="verbas/reembolsos_list.html",
        items_key="reembolsos",
        filter_key="filter",
        sort_fields=REEMBOLSOS.campos_ordenacao,
        extra_context={"spec": REEMBOLSOS},
        default_ordem="numero_sequencial",
        default_direcao="desc",
        tie_breaker="-id",
    )


@permission_required("verbas_indenizatorias.pode_gerenciar_reembolsos", raise_exception=True)
def add_reembolso_view(request):
    """Renderiza formulário de cadastro de novo reembolso."""
    form = ReembolsoForm(initial={"diaria": request.GET.get("diaria")} if request.GET.get("diaria") else None)
    return render(request, "verbas/add_reembolso.html", {"form": form})


@permission_required("verbas_indenizatorias.pode_gerenciar_reembolsos", raise_exception=True)
def gerenciar_reembolso_view(request, pk):
    """Renderiza painel de detalhes e gestão de um reembolso específico."""
    reembolso = get_object_or_404(ReembolsoCombustivel.objects.select_related("beneficiario", "processo", "diaria"), id=pk)
    comprovantes = reembolso.documentos.select_related("tipo").all()
    context = {
        "reembolso": reembolso,
        "comprovantes": comprovantes,
        "tipos_documento": _get_tipos_documento_verbas(),
        "pode_autorizar": request.user.has_perm("verbas_indenizatorias.pode_gerenciar_reembolsos"),
        "trechos": list(reembolso.trechos.all()),
        "pode_editar_trechos": pode_editar_trechos_reembolso(request.user, reembolso),
        "form_calculo": CalculoReembolsoForm(instance=reembolso) if reembolso_ajustavel(reembolso) else None,
    }
    return render(request, "verbas/edit_reembolso.html", context)


@permission_required("verbas_indenizatorias.pode_gerenciar_reembolsos", raise_exception=True)
def cancelar_reembolso_spoke_view(request, pk):
    """Renderiza spoke de confirmação de cancelamento de reembolso."""
    reembolso = get_object_or_404(ReembolsoCombustivel.objects.select_related("beneficiario", "processo"), id=pk)
    return render(request, "verbas/cancelar_reembolso_spoke.html", {
        "reembolso": reembolso,
        "entidade_paga": verba_esta_paga(reembolso),
    })


@require_GET
@login_required
def trechos_reembolso_spoke_view(request, pk):
    """Trechos feitos em veículo próprio, base da consulta de km."""
    reembolso = get_object_or_404(ReembolsoCombustivel.objects.select_related("beneficiario", "diaria", "processo"), id=pk)
    if not pode_ver_reembolso(request.user, reembolso):
        return HttpResponseForbidden("Acesso negado a este reembolso.")
    diaria = reembolso.diaria
    return render(request, "verbas/trechos_reembolso_spoke.html", {
        "reembolso": reembolso,
        "formset": TrechoReembolsoFormSet(instance=reembolso, prefix="trechos",
                                          periodo=(diaria.data_saida, diaria.data_retorno)),
        "editavel": pode_editar_trechos_reembolso(request.user, reembolso),
    })
