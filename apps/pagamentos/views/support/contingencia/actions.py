"""Acoes de contingencia (POST views)."""

import json
import logging

from django.contrib import messages
from django.contrib.auth.decorators import permission_required
from django.core.exceptions import ValidationError
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_POST

from apps.pagamentos import contingencias
from apps.pagamentos.domain_models import Contingencia, Processo
from commons.shared.access_utils import any_permission_required
from commons.workflow.excecoes import TransicaoBloqueada

logger = logging.getLogger(__name__)

# Quem pode abrir o painel e agir: o backoffice e cada aprovador (papéis de workflows/contingencia.yaml).
# Quem decide em cada etapa é o motor (papel da etapa da vez, ordem e segregação).
PERMISSOES_ANALISE_CONTINGENCIA = (
    "pagamentos.operador_contas_a_pagar",
    "pagamentos.pode_aprovar_contingencia_supervisor",
    "pagamentos.pode_aprovar_contingencia_ordenador",
    "pagamentos.pode_aprovar_contingencia_conselho",
    "pagamentos.pode_revisar_contingencia_contadora",
)


def _mensagens(exc) -> str:
    return " ".join(getattr(exc, "erros", None) or getattr(exc, "messages", None) or [str(exc)])


@require_POST
@permission_required("pagamentos.operador_contas_a_pagar", raise_exception=True)
def add_contingencia_action(request: HttpRequest) -> HttpResponse:
    """Cria uma contingencia (correcao manual) para um processo."""
    processo_id = (request.POST.get("processo_id", "") or "").strip()
    justificativa = (request.POST.get("justificativa", "") or "").strip()
    dados_propostos_raw = (request.POST.get("dados_propostos", "{}") or "{}").strip()
    liberar_edicao = request.POST.get("liberar_edicao") in {"on", "true", "1"}

    if not processo_id or not justificativa:
        messages.error(request, "Processo e justificativa são obrigatórios.")
        return redirect("pagamentos:contingencia_create")

    if not processo_id.isdigit():
        messages.error(request, "ID do Processo inválido.")
        return redirect("pagamentos:contingencia_create")

    processo = get_object_or_404(Processo, pk=int(processo_id))

    try:
        dados_propostos_raw_obj = json.loads(dados_propostos_raw) if dados_propostos_raw else {}
        dados_propostos = dados_propostos_raw_obj if isinstance(dados_propostos_raw_obj, dict) else {}
    except (json.JSONDecodeError, ValueError):
        dados_propostos = {}

    try:
        contingencia = contingencias.abrir(
            alvo=processo, usuario=request.user, justificativa=justificativa, dados_propostos=dados_propostos,
            liberar_edicao=liberar_edicao,
        )
    except (ValidationError, TransicaoBloqueada) as exc:
        logger.info("evento=contingencia_recusada processo_id=%s motivo=%s", processo_id, _mensagens(exc))
        messages.error(request, f"Dados propostos inválidos: {_mensagens(exc)}")
        return redirect("pagamentos:contingencia_create")

    messages.success(
        request,
        f"Contingência #{contingencia.pk} aberta com sucesso para o Processo #{processo.pk}. "
        f"Fluxo exigido: {' -> '.join(contingencias.cadeia(contingencia))}.",
    )
    return redirect("pagamentos:home_detail")


@require_POST
@any_permission_required(*PERMISSOES_ANALISE_CONTINGENCIA)
def analisar_contingencia_action(request: HttpRequest, pk: int) -> HttpResponse:
    """Aprova ou rejeita a etapa da vez, ou encerra a correção liberada."""
    acao = (request.POST.get("action", "")).strip()
    parecer = (request.POST.get("parecer", "")).strip()
    contingencia = get_object_or_404(Contingencia, pk=pk)

    try:
        if acao == "aprovar":
            contingencias.aprovar(contingencia, request.user, parecer)
            if contingencias.etapa_da_vez(contingencia):
                proxima = contingencia.workflow.definicao.transicoes[contingencias.etapa_da_vez(contingencia)].rotulo
                messages.success(request, f"Contingência #{contingencia.pk} aprovada. Próxima etapa: {proxima}.")
            else:
                messages.success(request, f"Contingência #{contingencia.pk} aprovada: {contingencia.rotulo_estado}.")
        elif acao == "rejeitar":
            contingencias.rejeitar(contingencia, request.user, parecer)
            messages.success(request, f"Contingência #{contingencia.pk} rejeitada.")
        elif acao == "encerrar_correcao":
            contingencias.encerrar_correcao(contingencia, request.user, parecer)
            messages.success(request, f"Contingência #{contingencia.pk}: correção encerrada, processo selado de novo.")
        else:
            messages.error(request, "Ação inválida.")
            return redirect("pagamentos:contingencias_list")
    except (TransicaoBloqueada, ValidationError) as exc:
        messages.error(request, _mensagens(exc))
        return redirect("pagamentos:contingencias_list")

    logger.info("mutation=analisar_contingencia contingencia_id=%s acao=%s user_id=%s estado=%s",
                contingencia.pk, acao, request.user.pk, contingencia.estado)
    return redirect("pagamentos:contingencias_list")


__all__ = [
    "add_contingencia_action",
    "analisar_contingencia_action",
]
