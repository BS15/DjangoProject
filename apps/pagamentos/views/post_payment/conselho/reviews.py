"""Telas de revisao da etapa de conselho fiscal."""

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect

from apps.pagamentos.domain_models import (
    AnaliseConselho,
    Processo,
    ReuniaoConselhoStatus,
)
from apps.pagamentos.services.conselho_fiscal import (
    membro_do_usuario,
    registrar_abertura,
)
from apps.pagamentos.views.acesso_fluxo import tela_de_painel
from apps.pagamentos.views.helpers import FilaRevisao, _processo_fila_detalhe_view


def _destino_fim_conselho(processo):
    if processo.reuniao_conselho_id:
        return "pagamentos:analise_reuniao_detail", {"reuniao_id": processo.reuniao_conselho_id}
    return "pagamentos:conselho_list", {}


FILA_CONSELHO = FilaRevisao(
    queue_key="conselho_queue",
    detail_view="pagamentos:conselho_processo_detail",
    destino_fim=_destino_fim_conselho,
    session_keys_to_clear=("conselho_reuniao_id",),
)


@tela_de_painel("pagamentos:conselho_list", "pagamentos.pode_auditar_conselho")
def conselho_processo_view(request, pk):
    """Revisa processo na etapa de conselho fiscal."""
    processo = get_object_or_404(Processo.objects.select_related("reuniao_conselho"), id=pk)
    reuniao = processo.reuniao_conselho
    if not reuniao:
        messages.error(request, f"Processo #{processo.id} não está vinculado a uma reunião do Conselho.")
        return redirect("pagamentos:conselho_list")
    if reuniao.status not in {ReuniaoConselhoStatus.AGENDADA, ReuniaoConselhoStatus.EM_ANALISE}:
        messages.error(request, f"A reunião {reuniao.numero}ª está concluída e não permite nova análise.")
        return redirect("pagamentos:conselho_list")

    registrar_abertura(processo, request.user)
    analise = AnaliseConselho.objects.filter(reuniao=reuniao, processo=processo).select_related("relator__usuario").first()
    membro = membro_do_usuario(request.user)
    return _processo_fila_detalhe_view(
        request,
        pk,
        permission="pagamentos.pode_auditar_conselho",
        fila=FILA_CONSELHO,
        template_name="pagamentos/conselho_processo.html",
        extra_context={
            "analise": analise,
            "pode_registrar_analise": bool(analise and membro and analise.relator_id == membro.pk),
            "situacoes_analise": [c for c in AnaliseConselho.SITUACAO_CHOICES if c[0] != AnaliseConselho.PENDENTE],
        },
    )


__all__ = ["FILA_CONSELHO", "conselho_processo_view"]
