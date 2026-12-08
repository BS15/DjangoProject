"""Actions (POST-only) de contratos pagos em parcelas."""

import logging

from django.contrib import messages
from django.contrib.auth.decorators import permission_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.pagamentos.domain_models import Contrato
from apps.pagamentos.forms import ContratoForm

logger = logging.getLogger(__name__)


@require_POST
@permission_required("pagamentos.operador_contas_a_pagar", raise_exception=True)
def add_contrato_action(request):
    """Cadastra o contrato; com erro, devolve o formulário preenchido."""
    form = ContratoForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Erro ao cadastrar o contrato. Verifique os campos.")
        return render(request, "pagamentos/contratos/contrato_form.html", {"form": form}, status=400)
    contrato = form.save()
    logger.info("mutation=add_contrato contrato_id=%s user_id=%s", contrato.pk, request.user.pk)
    messages.success(request, f"Contrato {contrato.numero} cadastrado.")
    return redirect("pagamentos:contratos_list")


@require_POST
@permission_required("pagamentos.operador_contas_a_pagar", raise_exception=True)
def edit_contrato_action(request, pk):
    """Atualiza o contrato (aditivo de valor, vigência, fiscal, ativo)."""
    contrato = get_object_or_404(Contrato, pk=pk)
    form = ContratoForm(request.POST, instance=contrato)
    if not form.is_valid():
        messages.error(request, "Erro ao atualizar o contrato. Verifique os campos.")
        parcelas = contrato.processos.select_related("credor").order_by("parcela_numero", "pk")
        return render(
            request,
            "pagamentos/contratos/contrato_form.html",
            {"contrato": contrato, "form": form, "parcelas": parcelas},
            status=400,
        )
    form.save()
    logger.info("mutation=edit_contrato contrato_id=%s user_id=%s", contrato.pk, request.user.pk)
    messages.success(request, f"Contrato {contrato.numero} atualizado.")
    return redirect("pagamentos:contrato_detail", pk=contrato.pk)


__all__ = ["add_contrato_action", "edit_contrato_action"]
