import logging

logger = logging.getLogger(__name__)

from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.pagamentos.services.cancelamentos import (
    cancelar_verba,
    extrair_dados_devolucao_do_post,
)
from apps.verbas_indenizatorias.forms import (
    CalculoReembolsoForm,
    ReembolsoForm,
    TrechoReembolsoFormSet,
)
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

    with transaction.atomic():
        reembolso = form.save()
        reembolso.criar_trechos_padrao()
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


@require_POST
@login_required
def salvar_trechos_reembolso_action(request, pk):
    """Grava os trechos em veículo próprio do reembolso."""
    from .panels import pode_editar_trechos_reembolso, pode_ver_reembolso

    with transaction.atomic():
        reembolso = get_object_or_404(
            ReembolsoCombustivel.objects.select_for_update().select_related("diaria", "processo"), id=pk
        )
        if not pode_ver_reembolso(request.user, reembolso) or not pode_editar_trechos_reembolso(request.user, reembolso):
            return HttpResponseForbidden(
                "Os trechos mudam pela gestão de reembolsos até a revisão, ou por quem pediu enquanto é rascunho."
            )
        diaria = reembolso.diaria
        formset = TrechoReembolsoFormSet(request.POST, instance=reembolso, prefix="trechos",
                                         periodo=(diaria.data_saida, diaria.data_retorno))
        if formset.is_valid():
            formset.save()
            logger.info("mutation=salvar_trechos_reembolso reembolso_id=%s user_id=%s", reembolso.id, request.user.pk)
            messages.success(request, "Trechos do reembolso atualizados.")
            return redirect("verbas_indenizatorias:diaria_detail", pk=diaria.pk)

    messages.error(request, "Erro ao salvar os trechos. Verifique os campos.")
    return render(request, "verbas/trechos_reembolso_spoke.html", {
        "reembolso": reembolso, "formset": formset, "editavel": True,
    }, status=400)


@require_POST
@permission_required("verbas_indenizatorias.pode_gerenciar_reembolsos", raise_exception=True)
def informar_calculo_reembolso_action(request, pk):
    """Contas a pagar informa o preço médio e os km; o sistema calcula o valor."""
    from .panels import reembolso_ajustavel

    with transaction.atomic():
        reembolso = get_object_or_404(ReembolsoCombustivel.objects.select_for_update(), id=pk)
        if not reembolso_ajustavel(reembolso):
            messages.error(request, f"O reembolso está {reembolso.rotulo_estado}: o cálculo não pode mais mudar.")
            return redirect("verbas_indenizatorias:reembolso_detail", pk=pk)
        form = CalculoReembolsoForm(request.POST, instance=reembolso)
        if form.is_valid():
            reembolso = form.save()
            logger.info("mutation=informar_calculo_reembolso reembolso_id=%s user_id=%s", reembolso.id, request.user.pk)
            messages.success(request, f"Cálculo registrado: R$ {reembolso.valor_total:.2f}.")
            return redirect("verbas_indenizatorias:reembolso_detail", pk=pk)

    for erros in form.errors.values():
        for erro in erros:
            messages.error(request, erro)
    return redirect("verbas_indenizatorias:reembolso_detail", pk=pk)
