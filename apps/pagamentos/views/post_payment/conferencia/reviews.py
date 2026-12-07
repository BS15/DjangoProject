"""Telas de revisao da etapa de conferencia."""


from apps.pagamentos.views.acesso_fluxo import tela_de_painel
from apps.pagamentos.views.helpers import FilaRevisao, _processo_fila_detalhe_view

FILA_CONFERENCIA = FilaRevisao(
    queue_key="conferencia_queue",
    detail_view="pagamentos:conferencia_processo_detail",
    destino_fim=lambda processo: ("pagamentos:conferencia_list", {}),
)


@tela_de_painel("pagamentos:conferencia_list", "pagamentos.operador_contas_a_pagar")
def conferencia_processo_view(request, pk):
    """Revisa processo na etapa de conferencia."""
    return _processo_fila_detalhe_view(
        request,
        pk,
        permission="pagamentos.operador_contas_a_pagar",
        fila=FILA_CONFERENCIA,
        template_name="pagamentos/conferencia_processo.html",
    )


__all__ = ["FILA_CONFERENCIA", "conferencia_processo_view"]
