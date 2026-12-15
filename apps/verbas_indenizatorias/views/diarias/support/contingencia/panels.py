"""Paineis de contingencia de diarias (GET-only). A lista e a análise ficam no painel único."""

from django.contrib.auth.decorators import permission_required
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_GET

from apps.verbas_indenizatorias.forms import ContingenciaDiariaForm
from apps.verbas_indenizatorias.models import Diaria


@require_GET
@permission_required("pagamentos.operador_contas_a_pagar", raise_exception=True)
def add_contingencia_diaria_view(request, pk):
    """Formulario de abertura de contingencia para diaria."""
    diaria = get_object_or_404(Diaria.objects.select_related("beneficiario"), pk=pk)
    form = ContingenciaDiariaForm()
    return render(
        request,
        "verbas/add_contingencia_diaria.html",
        {
            "form": form,
            "diaria": diaria,
        },
    )


__all__ = ["add_contingencia_diaria_view"]
