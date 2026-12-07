"""Telas de revisao da etapa de arquivamento."""

from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_GET

from apps.pagamentos.domain_models import Processo
from apps.pagamentos.fluxo import acao_disponivel
from apps.pagamentos.views.acesso_fluxo import pode_operar_tela, tela_de_painel


@require_GET
@tela_de_painel("pagamentos:arquivamento_list", "pagamentos.pode_arquivar")
def arquivar_processo_view(request, pk):
    """Exibe a ficha de conferencia pre-arquivamento de um processo."""
    processo = get_object_or_404(Processo, id=pk)
    elegivel = acao_disponivel(processo, "arquivar")

    return render(
        request,
        "pagamentos/arquivar_processo.html",
        {
            "processo": processo,
            "elegivel_para_arquivamento": elegivel,
            "pode_interagir": pode_operar_tela(request.user, "pagamentos:arquivamento_list", "pagamentos.pode_arquivar"),
        },
    )


__all__ = ["arquivar_processo_view"]
