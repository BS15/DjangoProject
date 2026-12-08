"""Panels (GET-only) de contratos pagos em parcelas."""

from django.contrib.auth.decorators import permission_required
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_GET

from apps.pagamentos.domain_models import Contrato
from apps.pagamentos.forms import ContratoForm


@require_GET
@permission_required("pagamentos.operador_contas_a_pagar", raise_exception=True)
def contratos_list_view(request):
    """Lista os contratos com valor total, pago, comprometido e saldo."""
    contratos = Contrato.objects.select_related("credor", "fiscal").order_by("-ativo", "numero")
    return render(request, "pagamentos/contratos/contratos_list.html", {"contratos": contratos})


@require_GET
@permission_required("pagamentos.operador_contas_a_pagar", raise_exception=True)
def add_contrato_view(request):
    """Formulário de novo contrato."""
    return render(request, "pagamentos/contratos/contrato_form.html", {"form": ContratoForm()})


@require_GET
@permission_required("pagamentos.operador_contas_a_pagar", raise_exception=True)
def contrato_detail_view(request, pk):
    """Contrato com o formulário de edição e as parcelas (processos) ligadas a ele."""
    contrato = get_object_or_404(Contrato.objects.select_related("credor", "fiscal"), pk=pk)
    parcelas = contrato.processos.select_related("credor").order_by("parcela_numero", "pk")
    return render(
        request,
        "pagamentos/contratos/contrato_form.html",
        {"contrato": contrato, "form": ContratoForm(instance=contrato), "parcelas": parcelas},
    )


__all__ = ["add_contrato_view", "contrato_detail_view", "contratos_list_view"]
