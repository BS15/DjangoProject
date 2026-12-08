"""Validadores do fluxo de pagamento.

As regras de transição (o antigo turnpike) são guardas do workflow: ``apps/pagamentos/workflow_regras.py``.
"""

import logging

logger = logging.getLogger(__name__)



def validar_completude_recolhimento_impostos(processo, exigir_comprovante: bool = True):
    """Valida se o processo de IMPOSTOS tem o recolhimento (relação, guia e comprovante) completo.

    Na baixa (``exigir_comprovante=False``) bastam relação e guia: o comprovante é o da própria baixa.
    """
    tipo_pagamento_nome = ""
    if getattr(processo, "tipo_pagamento_id", None):
        try:
            tipo_pagamento_nome = (processo.tipo_pagamento.tipo_pagamento or "").upper()
        except AttributeError:
            tipo_pagamento_nome = ""

    if "IMPOSTO" not in tipo_pagamento_nome:
        return []

    from apps.retencoes.services.impostos import (
        verificar_completude_documentos_impostos,
    )

    pendentes = verificar_completude_documentos_impostos(processo, exigir_comprovante=exigir_comprovante)
    if not pendentes:
        return []

    exigidos = "relação, guia e comprovante" if exigir_comprovante else "relação e guia"
    return [
        (
            "Para avançar o processo de recolhimento de impostos, o recolhimento do código de imposto × "
            f"competência deve ter {exigidos}. Pendente(s): {', '.join(pendentes)}."
        )
    ]


def pode_limpar_pendencias_impostos(processo) -> bool:
    """Retorna True quando a documentação de recolhimento de impostos está completa."""
    return not validar_completude_recolhimento_impostos(processo)


def validar_regras_processo(cleaned_data):
    """
    Valida regras de negócio do formulário de processo.

    Retorna um dicionário no formato ``{campo: ValidationError}``.
    """
    errors = {}

    # Valores e data de pagamento não são campos da capa (derivam dos documentos fiscais e do
    # comprovante); as regras entre eles ficam em ``Processo.clean`` e nas guardas do workflow.
    return errors


