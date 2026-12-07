import logging

logger = logging.getLogger(__name__)

from django.contrib import messages
from django.contrib.auth.decorators import permission_required
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.pagamentos.services.cancelamentos import (
    cancelar_verba,
    extrair_dados_devolucao_do_post,
)
from apps.verbas_indenizatorias.forms import ReembolsoForm
from apps.verbas_indenizatorias.models import (
    ReembolsoCombustivel,
)


@require_POST
@permission_required("verbas_indenizatorias.pode_gerenciar_reembolsos", raise_exception=True)
def add_reembolso_action(request):
    form = ReembolsoForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Erro ao salvar. Verifique os campos.")
        return render(request, "verbas/add_reembolso.html", {"form": form}, status=400)

    reembolso = form.save()
    logger.info("mutation=add_reembolso reembolso_id=%s user_id=%s", reembolso.id, request.user.pk)
    messages.success(request, "Reembolso cadastrado com sucesso.")
    return redirect("verbas_indenizatorias:reembolso_detail", pk=reembolso.id)


@require_POST
@permission_required("verbas_indenizatorias.pode_gerenciar_reembolsos", raise_exception=True)
def solicitar_autorizacao_reembolso_action(request, pk):
    reembolso = get_object_or_404(ReembolsoCombustivel, id=pk)
    try:
        reembolso.transicionar("solicitar", request.user)
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
        return redirect("verbas_indenizatorias:reembolso_detail", pk=reembolso.id)
    logger.info("mutation=solicitar_autorizacao_reembolso reembolso_id=%s user_id=%s", reembolso.id, request.user.pk)
    messages.success(request, "Solicitação de reembolso enviada para autorização.")
    return redirect("verbas_indenizatorias:reembolso_detail", pk=reembolso.id)


@require_POST
@permission_required("verbas_indenizatorias.pode_gerenciar_reembolsos", raise_exception=True)
def autorizar_reembolso_action(request, pk):
    reembolso = get_object_or_404(ReembolsoCombustivel, id=pk)
    try:
        reembolso.transicionar("autorizar", request.user)
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
        return redirect("verbas_indenizatorias:reembolso_detail", pk=reembolso.id)
    logger.info("mutation=autorizar_reembolso reembolso_id=%s user_id=%s", reembolso.id, request.user.pk)
    messages.success(request, "Reembolso autorizado com sucesso.")
    return redirect("verbas_indenizatorias:reembolso_detail", pk=reembolso.id)


@require_POST
@permission_required("verbas_indenizatorias.pode_gerenciar_reembolsos", raise_exception=True)
def cancelar_reembolso_action(request, pk):
    justificativa = (request.POST.get("justificativa") or "").strip()
    if not justificativa:
        messages.error(request, "A justificativa do cancelamento é obrigatória.")
        return redirect("verbas_indenizatorias:cancelar_reembolso_spoke", pk=pk)

    reembolso = get_object_or_404(ReembolsoCombustivel.objects.select_related("processo", "diaria__processo"), id=pk)
    try:
        cancelar_verba(reembolso, justificativa, request.user, dados_devolucao=extrair_dados_devolucao_do_post(request))
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
        return redirect("verbas_indenizatorias:cancelar_reembolso_spoke", pk=pk)

    logger.info("mutation=cancelar_reembolso reembolso_id=%s user_id=%s", reembolso.id, request.user.pk)
    messages.warning(request, "Reembolso cancelado.")
    return redirect("verbas_indenizatorias:reembolso_detail", pk=reembolso.id)
