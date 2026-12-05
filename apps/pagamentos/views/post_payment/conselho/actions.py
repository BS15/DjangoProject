"""Acoes POST da etapa de conselho fiscal."""

from django.contrib.auth.decorators import permission_required
from django.http import HttpRequest, HttpResponse
from django.views.decorators.http import require_POST

from apps.pagamentos.domain_models import ProcessoStatus, ReuniaoConselhoStatus
from apps.pagamentos.services.revisao_fluxo import TransicaoNaoPermitida
from apps.pagamentos.views.helpers import _aprovar_processo_view, _recusar_processo_view

from .reviews import FILA_CONSELHO

REUNIAO_STATUS_ATIVA = {ReuniaoConselhoStatus.AGENDADA, ReuniaoConselhoStatus.EM_ANALISE}


def _exigir_reuniao_ativa(processo):
    """pagamentos.md §16.6: o conselho só delibera processos em pauta de reunião ativa."""
    reuniao = processo.reuniao_conselho
    if reuniao is None or reuniao.status not in REUNIAO_STATUS_ATIVA:
        raise TransicaoNaoPermitida(
            f"Ação não permitida: o processo #{processo.pk} não está na pauta de uma reunião ativa do Conselho."
        )


@require_POST
@permission_required("pagamentos.pode_auditar_conselho", raise_exception=True)
def aprovar_conselho_action(request: HttpRequest, pk: int) -> HttpResponse:
    """Aprova processo no conselho via rota direta."""
    return _aprovar_processo_view(
        request,
        pk,
        permission="pagamentos.pode_auditar_conselho",
        new_status=ProcessoStatus.APROVADO_PENDENTE_ARQUIVAMENTO,
        status_origem=ProcessoStatus.CONTABILIZADO_CONSELHO,
        validar=_exigir_reuniao_ativa,
        fila=FILA_CONSELHO,
        success_message="Processo #{processo_id} aprovado pelo Conselho e liberado para arquivamento!",
        redirect_to="pagamentos:conselho_list",
    )


@require_POST
@permission_required("pagamentos.pode_auditar_conselho", raise_exception=True)
def recusar_conselho_action(request: HttpRequest, pk: int) -> HttpResponse:
    """Recusa processo no conselho e devolve para contabilizacao."""
    return _recusar_processo_view(
        request,
        pk,
        permission="pagamentos.pode_auditar_conselho",
        status_devolucao=ProcessoStatus.PAGO_A_CONTABILIZAR,
        status_origem=ProcessoStatus.CONTABILIZADO_CONSELHO,
        validar=_exigir_reuniao_ativa,
        fila=FILA_CONSELHO,
        error_message="Processo #{processo_id} recusado pelo Conselho Fiscal e devolvido para a Contabilidade!",
        redirect_to="pagamentos:conselho_list",
    )


__all__ = ["aprovar_conselho_action", "recusar_conselho_action"]
