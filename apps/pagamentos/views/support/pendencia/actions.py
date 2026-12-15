"""Acoes POST do painel de pendencias."""

from django.contrib import messages
from django.contrib.auth.decorators import permission_required
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect
from django.views.decorators.http import require_POST

from apps.pagamentos import pendencias
from apps.pagamentos.domain_models import Pendencia
from commons.shared.text_tools import ids_inteiros

# Ações oferecidas na tela; o motor confere papel, estado de origem e justificativa.
ACOES_LOTE = {pendencias.ACAO_RESOLVER, pendencias.ACAO_DISPENSAR}


@require_POST
@permission_required("pagamentos.operador_contas_a_pagar", raise_exception=True)
def atualizar_pendencias_lote_action(request: HttpRequest) -> HttpResponse:
    """Resolve ou dispensa (com justificativa) as pendências selecionadas, pelo workflow ``pendencia``."""
    acao_lote = (request.POST.get("acao_lote") or "").strip().lower()
    justificativa = (request.POST.get("justificativa") or "").strip()
    ids_selecionados = ids_inteiros(request.POST.getlist("pendencias_selecionadas"))
    pendencia_id_unica = (request.POST.get("pendencia_id") or "").strip()

    if not ids_selecionados and pendencia_id_unica:
        ids_selecionados = ids_inteiros([pendencia_id_unica])

    if not ids_selecionados:
        messages.warning(request, "Selecione ao menos uma pendência para executar a ação em lote.")
        return redirect("pagamentos:pendencias_list")

    if acao_lote not in ACOES_LOTE:
        messages.error(request, "Ação em lote inválida para pendências.")
        return redirect("pagamentos:pendencias_list")

    selecionadas = list(Pendencia.objects.filter(id__in=ids_selecionados))
    total_nao_encontradas = len(set(ids_selecionados)) - len(selecionadas)
    feitas, recusas = pendencias.executar_em_lote(selecionadas, acao_lote, request.user, justificativa)

    if feitas:
        messages.success(request, f"{len(feitas)} pendência(s): {feitas[0].rotulo_estado}.")
    for pk, erros in recusas.items():
        messages.error(request, f"Pendência #{pk}: {' '.join(erros)}")
    if total_nao_encontradas:
        messages.warning(request, f"{total_nao_encontradas} pendência(s) não foram encontradas.")

    return redirect("pagamentos:pendencias_list")


__all__ = ["atualizar_pendencias_lote_action"]
