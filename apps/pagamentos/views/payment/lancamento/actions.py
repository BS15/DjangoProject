"""Acoes POST da etapa de lancamento bancario."""

from django.contrib import messages
from django.contrib.auth.decorators import permission_required
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_POST

from apps.pagamentos.domain_models import Processo, ProcessoStatus
from apps.pagamentos.services.codigo_barras import extrair_codigos_barras_do_processo
from apps.pagamentos.views.helpers import _processar_acao_lote
from commons.shared.text_tools import ids_inteiros


@require_POST
@permission_required("pagamentos.operador_contas_a_pagar", raise_exception=True)
def separar_para_lancamento_bancario_action(request: HttpRequest) -> HttpResponse:
    """Armazena em sessao os processos selecionados para lancamento."""
    selecionados = ids_inteiros(request.POST.getlist("processos_selecionados"))

    if not selecionados:
        messages.warning(request, "Nenhum processo foi selecionado.")
        return redirect("pagamentos:contas_a_pagar_list")

    request.session["processos_lancamento"] = selecionados
    return redirect("pagamentos:lancamento_bancario_list")


@require_POST
@permission_required("pagamentos.operador_contas_a_pagar", raise_exception=True)
def marcar_como_lancado_action(request: HttpRequest) -> HttpResponse:
    """Move processo para LANCADO - AGUARDANDO COMPROVANTE."""
    return _processar_acao_lote(
        request,
        param_name="processo_id",
        status_origem_esperado=ProcessoStatus.A_PAGAR_AUTORIZADO,
        status_destino=ProcessoStatus.LANCADO_AGUARDANDO_COMPROVANTE,
        msg_sucesso="Processo #{processo_id} marcado como lançado com sucesso.",
        msg_vazio="ID de processo inválido.",
        msg_sem_elegiveis=(
            "Ação negada para o Processo #{processo_id}: o status atual não permite marcar como lançado."
        ),
        msg_ignorados="{count} processo(s) ignorado(s) por estarem em outro estágio do fluxo.",
        redirect_to="pagamentos:lancamento_bancario_list",
    )


@require_POST
@permission_required("pagamentos.operador_contas_a_pagar", raise_exception=True)
def desmarcar_lancamento_action(request: HttpRequest) -> HttpResponse:
    """Reverte lancamento bancario para A PAGAR - AUTORIZADO."""
    return _processar_acao_lote(
        request,
        param_name="processo_id",
        status_origem_esperado=ProcessoStatus.LANCADO_AGUARDANDO_COMPROVANTE,
        status_destino=ProcessoStatus.A_PAGAR_AUTORIZADO,
        msg_sucesso="Lançamento do Processo #{processo_id} desmarcado.",
        msg_vazio="ID de processo inválido.",
        msg_sem_elegiveis=(
            "Ação negada para o Processo #{processo_id}: o status atual não permite desmarcar lançamento."
        ),
        msg_ignorados="{count} processo(s) ignorado(s) por estarem em outro estágio do fluxo.",
        redirect_to="pagamentos:lancamento_bancario_list",
    )


@require_POST
@permission_required("pagamentos.operador_contas_a_pagar", raise_exception=True)
def extrair_codigos_barras_lancamento_action(request: HttpRequest) -> HttpResponse:
    """Extrai a linha digitável dos boletos de um processo da rodada de lançamento.

    Só vale para processos selecionados para esta rodada e ainda a lançar
    (A PAGAR - AUTORIZADO): é onde a linha digitável é usada.
    """
    ids = ids_inteiros([request.POST.get("processo_id")])
    rodada = request.session.get("processos_lancamento", [])
    if not ids or ids[0] not in rodada:
        messages.error(request, "Processo fora da rodada de lançamento atual.")
        return redirect("pagamentos:lancamento_bancario_list")

    processo = get_object_or_404(Processo.objects.select_related("status"), id=ids[0])
    status_atual = (processo.status.opcao_status if processo.status else "").upper()
    if status_atual != ProcessoStatus.A_PAGAR_AUTORIZADO.upper():
        messages.error(
            request,
            f"Processo #{processo.id}: a extração só é permitida em processos autorizados ainda não lançados.",
        )
        return redirect("pagamentos:lancamento_bancario_list")

    total, sucessos = extrair_codigos_barras_do_processo(processo)
    falhas = total - sucessos
    if total == 0:
        messages.warning(request, f"Processo #{processo.id}: nenhum documento do tipo BOLETO BANCÁRIO com arquivo.")
    elif falhas == 0:
        messages.success(request, f"Processo #{processo.id}: {sucessos} código(s) de barras extraído(s).")
    elif sucessos == 0:
        messages.error(request, f"Processo #{processo.id}: não foi possível extrair o código de barras de {total} boleto(s).")
    else:
        messages.warning(
            request,
            f"Processo #{processo.id}: {sucessos} de {total} boleto(s) extraído(s); {falhas} falha(s).",
        )
    return redirect("pagamentos:lancamento_bancario_list")


__all__ = [
    "desmarcar_lancamento_action",
    "extrair_codigos_barras_lancamento_action",
    "marcar_como_lancado_action",
    "separar_para_lancamento_bancario_action",
]
