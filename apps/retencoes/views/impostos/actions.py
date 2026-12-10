"""Views de ação para agrupamento de retenções e operações de imposto."""

import logging

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.retencoes import fluxo
from apps.retencoes.models import RetencaoImposto
from apps.retencoes.services.impostos import (
    agrupar_retencoes_em_recolhimentos,
    anexar_guia_recolhimento,
    avisos_competencia_em_curso,
    confirmar_recolhimento,
)
from apps.retencoes.views.acesso import acao_de_fluxo
from commons.workflow.avisos import registrar_avisos

logger = logging.getLogger(__name__)


@require_POST
@acao_de_fluxo(fluxo.ACAO_AGRUPAR, "retencoes.pode_agrupar_retencoes")
def preparar_revisao_agrupamento_action(request: HttpRequest) -> HttpResponse:
    """Recebe a seleção de retenções e redireciona para a página de revisão do agrupamento."""
    selecionados = request.POST.getlist("retencao_ids") or request.POST.getlist("itens_selecionados")

    if not selecionados:
        messages.warning(request, "Nenhum item selecionado para agrupar.")
        return redirect('retencoes:impostos_list')

    ids_param = ",".join(str(i) for i in selecionados)
    url = reverse("retencoes:revisar_agrupamento_detail") + f"?ids={ids_param}"
    return redirect(url)


@require_POST
@acao_de_fluxo(fluxo.ACAO_AGRUPAR, "retencoes.pode_agrupar_retencoes")
def agrupar_retencoes_action(request: HttpRequest) -> HttpResponse:
    """Agrupa as retenções selecionadas: um processo de recolhimento por (código, competência)."""
    selecionados = [i for i in (request.POST.getlist("retencao_ids") or request.POST.getlist("itens_selecionados"))
                    if str(i).isdigit()]

    if not selecionados:
        messages.warning(request, "Nenhum item selecionado para agrupar.")
        return redirect('retencoes:impostos_list')

    try:
        with transaction.atomic():
            retencoes = list(
                RetencaoImposto.objects.select_for_update()
                .select_related("codigo", "beneficiario", "nota_fiscal")
                .filter(
                    id__in=selecionados,
                    processo_pagamento__isnull=True,
                    estado__in=fluxo.estados_com_etiqueta(fluxo.AGRUPAVEL),
                )
            )
            if not retencoes:
                messages.warning(request, "Nenhuma retenção elegível para agrupamento foi encontrada.")
                return redirect('retencoes:impostos_list')

            # Competência em curso: não bloqueia, mas exige "Estou ciente" e fica registrado no processo.
            avisos = avisos_competencia_em_curso(retencoes)
            if avisos and not request.POST.get("confirmar_avisos"):
                for aviso in avisos:
                    messages.error(request, aviso["mensagem"])
                messages.error(request, 'Confirme "Estou ciente" na revisão para agrupar assim mesmo.')
                ids = ",".join(str(r.pk) for r in retencoes)
                return redirect(reverse("retencoes:revisar_agrupamento_detail") + f"?ids={ids}")
            resultado = agrupar_retencoes_em_recolhimentos(retencoes, request.user)
            for processo in resultado.processos_criados + resultado.processos_atualizados:
                registrar_avisos(processo, avisos, request.user, contexto="agrupamento de retenções",
                                 codigo_padrao="retencao_competencia_em_curso")
    except ValidationError as exc:
        for msg in exc.messages:
            messages.error(request, msg)
        return redirect('retencoes:impostos_list')

    for recusa in resultado.recusas:
        messages.warning(request, recusa)
    for aviso in resultado.avisos:
        messages.warning(request, aviso)

    processos = resultado.processos
    if not processos:
        return redirect('retencoes:impostos_list')

    for processo in resultado.processos_criados:
        logger.info("mutation=agrupar_retencoes novo_processo_id=%s user_id=%s", processo.id, request.user.pk)
    for processo in resultado.processos_atualizados:
        logger.info("mutation=agrupar_retencoes_tardias processo_id=%s user_id=%s", processo.id, request.user.pk)

    if resultado.processos_criados:
        ids = ", ".join(f"#{p.id}" for p in resultado.processos_criados)
        messages.success(request, f"Processo(s) de recolhimento gerado(s) com sucesso: {ids}.")
    if resultado.processos_atualizados:
        ids = ", ".join(f"#{p.id}" for p in resultado.processos_atualizados)
        messages.success(request, f"Retenções incluídas no(s) processo(s) de recolhimento existente(s): {ids}.")

    if len(processos) == 1:
        return redirect("pagamentos:process_detail", pk=processos[0].id)
    return redirect(reverse("retencoes:impostos_list") + "?visao=recolhimento")


def _recolhimento_id_do_post(request):
    recolhimento_id = (request.POST.get("recolhimento_id") or "").strip()
    return int(recolhimento_id) if recolhimento_id.isdigit() else None


@require_POST
@acao_de_fluxo(fluxo.ACAO_REGISTRAR_RECOLHIMENTO, "retencoes.pode_registrar_recolhimento")
def anexar_guia_recolhimento_action(request: HttpRequest) -> HttpResponse:
    """Anexa (ou troca) a guia do recolhimento, com valor e vencimento, antes da autorização."""
    destino = reverse("retencoes:impostos_list") + "?visao=recolhimento"
    recolhimento_id = _recolhimento_id_do_post(request)
    if recolhimento_id is None:
        messages.error(request, "Recolhimento inválido.")
        return redirect(destino)

    try:
        recolhimento = anexar_guia_recolhimento(
            recolhimento_id,
            request.FILES.get("guia_arquivo"),
            request.POST.get("valor_guia"),
            request.POST.get("vencimento_guia"),
            request.user,
        )
    except ValidationError as exc:
        for msg in exc.messages:
            messages.error(request, msg)
        return redirect(destino)

    logger.info(
        "mutation=anexar_guia_recolhimento recolhimento_id=%s processo_id=%s user_id=%s",
        recolhimento.pk, recolhimento.processo_recolhimento_id, request.user.pk,
    )
    mensagem = (
        f"Guia anexada ao {recolhimento} (Processo #{recolhimento.processo_recolhimento_id}): "
        f"vencimento {recolhimento.vencimento_guia:%d/%m/%Y}. O processo já pode ir para autorização."
    )
    if recolhimento.encargos:
        mensagem += (
            f" A guia inclui R$ {recolhimento.encargos:.2f} de multa e juros, pagos neste processo; o valor deve "
            "ser ressarcido ao órgão pelo servidor responsável pelo atraso."
        )
    messages.success(request, mensagem)
    return redirect(destino)


@require_POST
@acao_de_fluxo(fluxo.ACAO_REGISTRAR_RECOLHIMENTO, "retencoes.pode_registrar_recolhimento")
def confirmar_recolhimento_action(request: HttpRequest) -> HttpResponse:
    """Confirma o comprovante que veio da baixa do processo: as retenções ficam recolhidas."""
    destino = reverse("retencoes:impostos_list") + "?visao=recolhimento"
    recolhimento_id = _recolhimento_id_do_post(request)
    if recolhimento_id is None:
        messages.warning(request, "Selecione o recolhimento a confirmar.")
        return redirect('retencoes:impostos_list')

    try:
        recolhimento = confirmar_recolhimento(recolhimento_id, request.user)
    except ValidationError as exc:
        for msg in exc.messages:
            messages.error(request, msg)
        return redirect(destino)

    logger.info(
        "mutation=confirmar_recolhimento recolhimento_id=%s processo_id=%s user_id=%s",
        recolhimento.pk, recolhimento.processo_recolhimento_id, request.user.pk,
    )
    messages.success(
        request,
        f"{recolhimento} confirmado (Processo #{recolhimento.processo_recolhimento_id}): retenções recolhidas.",
    )
    return redirect(destino)


__all__ = [
    "agrupar_retencoes_action",
    "anexar_guia_recolhimento_action",
    "confirmar_recolhimento_action",
    "preparar_revisao_agrupamento_action",
]
