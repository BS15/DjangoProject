"""Helpers do fluxo financeiro — re-exporta API pública dos submódulos.

Organização por responsabilidade:
- audit_builders.py: builders de payloads de auditoria e histórico
- payment_builders.py: builders de dados para painéis de pagamento e ações em lote
- workflows.py: filas de revisão, aprovação/recusa e formulários de fluxo
"""
from .audit_builders import (
    _aplicar_filtros_historico,
    _build_history_record,
    _build_payload_documentos_processo_auditoria,
    _build_payload_processo_detalhes,
    _get_unified_history,
)
from .contingencias import (
    abrir_contingencia,
    determinar_requisitos_contingencia,
    normalizar_dados_propostos_contingencia,
    processar_aprovacao_contingencia,
    processar_revisao_contadora_contingencia,
    serializar_dados_propostos_contingencia,
    sincronizar_flag_contingencia_processo,
)
from .errors import ArquivamentoDefinitivoError, ArquivamentoSemDocumentosError
from .payment_builders import (
    _aplicar_filtros_contas_a_pagar,
    _build_detalhes_pagamento,
    _consolidar_totais_pagamento,
    _executar_transicao_em_lote,
    _gerar_agrupamentos_contas_a_pagar,
    _obter_estatisticas_boletos,
    _processar_acao_lote,
)
from .workflows import (
    FilaRevisao,
    _aprovar_processo_view,
    _handle_queue_navigation,
    _iniciar_fila_sessao,
    _processo_fila_detalhe_view,
    _recusar_processo_view,
)

__all__ = [
    "ArquivamentoDefinitivoError",
    "ArquivamentoSemDocumentosError",
    "FilaRevisao",
    "_aplicar_filtros_contas_a_pagar",
    "_aplicar_filtros_historico",
    "_aprovar_processo_view",
    "_build_detalhes_pagamento",
    "_build_history_record",
    "_build_payload_documentos_processo_auditoria",
    "_build_payload_processo_detalhes",
    "_consolidar_totais_pagamento",
    "_executar_transicao_em_lote",
    "_gerar_agrupamentos_contas_a_pagar",
    "_get_unified_history",
    "_handle_queue_navigation",
    "_iniciar_fila_sessao",
    "_obter_estatisticas_boletos",
    "_processar_acao_lote",
    "_processo_fila_detalhe_view",
    "_recusar_processo_view",
    "abrir_contingencia",
    "determinar_requisitos_contingencia",
    "normalizar_dados_propostos_contingencia",
    "processar_aprovacao_contingencia",
    "processar_revisao_contadora_contingencia",
    "serializar_dados_propostos_contingencia",
    "sincronizar_flag_contingencia_processo",
]
