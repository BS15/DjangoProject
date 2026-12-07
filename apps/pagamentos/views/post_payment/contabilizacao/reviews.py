"""Telas de revisao da etapa de contabilizacao."""


from apps.pagamentos.views.acesso_fluxo import tela_de_painel
from apps.pagamentos.views.helpers import FilaRevisao, _processo_fila_detalhe_view

FILA_CONTABILIZACAO = FilaRevisao(
    queue_key="contabilizacao_queue",
    detail_view="pagamentos:contabilizacao_processo_detail",
    destino_fim=lambda processo: ("pagamentos:contabilizacao_list", {}),
)


@tela_de_painel("pagamentos:contabilizacao_list", "pagamentos.pode_contabilizar")
def contabilizacao_processo_view(request, pk):
    """Revisa processo na etapa de contabilizacao."""
    return _processo_fila_detalhe_view(
        request,
        pk,
        permission="pagamentos.pode_contabilizar",
        fila=FILA_CONTABILIZACAO,
        template_name="pagamentos/contabilizacao_processo.html",
    )


__all__ = ["FILA_CONTABILIZACAO", "contabilizacao_processo_view"]
