"""Acoes de contingencia de diarias (POST-only).

Abre a contingência geral (``apps/pagamentos/contingencias.py``) sobre a diária; a análise é feita
no painel único de contingências.
"""

from django.contrib import messages
from django.contrib.auth.decorators import permission_required
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_POST

from apps.pagamentos import contingencias
from apps.verbas_indenizatorias.forms import ContingenciaDiariaForm
from apps.verbas_indenizatorias.models import Diaria
from commons.workflow.excecoes import TransicaoBloqueada


@require_POST
@permission_required("pagamentos.operador_contas_a_pagar", raise_exception=True)
def add_contingencia_diaria_action(request, pk):
    """Cria contingencia de retificacao para diaria."""
    diaria = get_object_or_404(Diaria, pk=pk)
    form = ContingenciaDiariaForm(request.POST)

    if not form.is_valid():
        for field_errors in form.errors.values():
            for err in field_errors:
                messages.error(request, err)
        return redirect("verbas_indenizatorias:contingencia_diaria_create", pk=pk)

    cd = form.cleaned_data
    try:
        contingencia = contingencias.abrir(
            alvo=diaria, usuario=request.user, justificativa=cd["justificativa"],
            dados_propostos={cd["campo_corrigido"]: cd["valor_proposto"]},
        )
    except ValidationError as exc:
        messages.error(request, f"Erro ao abrir contingência: {' '.join(exc.messages)}")
        return redirect("verbas_indenizatorias:contingencia_diaria_create", pk=pk)
    except TransicaoBloqueada as exc:
        messages.error(request, f"Erro ao abrir contingência: {' '.join(exc.erros)}")
        return redirect("verbas_indenizatorias:contingencia_diaria_create", pk=pk)

    messages.success(
        request,
        f"Contingência #{contingencia.pk} aberta para a Diária #{diaria.pk}. "
        f"Aprovação: {' → '.join(contingencias.cadeia(contingencia))}.",
    )
    return redirect("verbas_indenizatorias:diaria_detail", pk=pk)


__all__ = ["add_contingencia_diaria_action"]
