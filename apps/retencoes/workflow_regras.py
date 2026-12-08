"""Blocos de domínio do workflow ``retencao_imposto``.

Carregado por ``autodiscover_modules``. Quais blocos valem em cada transição está em
``workflows/retencao_imposto.yaml``; aqui só a regra.
"""

from __future__ import annotations

from apps.retencoes.fluxo import ACOES_RETENCAO, RETENCAO_IMPOSTO
from commons.workflow.registro import guarda, registrar_uso

registrar_uso(RETENCAO_IMPOSTO, acoes=ACOES_RETENCAO)


@guarda(
    "vinculada_a_processo_de_recolhimento",
    "A retenção está vinculada ao processo de recolhimento do seu código × competência.",
)
def vinculada_a_processo_de_recolhimento(obj):
    if obj.processo_pagamento_id:
        return []
    return [f"A retenção {obj} ainda não está vinculada a um processo de recolhimento."]


@guarda(
    "guia_e_comprovante_do_recolhimento",
    "O recolhimento do processo da retenção tem guia e comprovante anexados.",
)
def guia_e_comprovante_do_recolhimento(obj):
    from apps.retencoes.models import DocumentoPagamentoImposto

    recolhimento = (
        DocumentoPagamentoImposto.objects.filter(processo_recolhimento_id=obj.processo_pagamento_id).first()
        if obj.processo_pagamento_id else None
    )
    if recolhimento is not None and recolhimento.guia_e_comprovante_anexados:
        return []
    return [f"O recolhimento da retenção {obj} ainda não tem guia e comprovante anexados."]


@guarda(
    "processo_de_origem_nao_encerrado_sem_pagamento",
    "O processo que reteve não terminou sem pagamento (ex.: cancelado): só se recolhe imposto de pagamento feito "
    "ou a fazer.",
)
def processo_de_origem_nao_encerrado_sem_pagamento(obj):
    from apps.pagamentos import fluxo as fluxo_pagamento

    processo = obj.nota_fiscal.processo if obj.nota_fiscal_id else None
    if processo is None or processo.estado not in fluxo_pagamento.estados_encerrados_sem_pagamento():
        return []
    return [(f"A retenção {obj} é da nota do Processo #{processo.pk}, {processo.rotulo_estado}: o pagamento não "
             "aconteceu e não há imposto a recolher.")]
