"""Receptores de sinais de outros fluxos que geram valores a receber.

* ``apps.retencoes.sinais.encargos_de_atraso`` (guia de recolhimento paga com multa e juros): abre a
  irregularidade EM APURAÇÃO, com o responsável a designar pelo ordenador. Conectado só se o sinal
  existir (o módulo de retenções o define).
"""

from __future__ import annotations

import importlib
import logging

logger = logging.getLogger(__name__)


def ao_registrar_encargos_de_atraso(sender=None, *, recolhimento, valor, usuario=None, **kwargs):
    from apps.valores_receber.services import registrar_encargos_de_atraso

    processo = recolhimento.processo_recolhimento
    if processo is None:
        return None
    codigo = getattr(getattr(recolhimento, "codigo_imposto", None), "codigo", "") or ""
    competencia = getattr(recolhimento, "competencia", None)
    referencia = " ".join(p for p in (f"código {codigo}" if codigo else "",
                                      f"competência {competencia:%m/%Y}" if competencia else "") if p)
    descricao = (
        f"Multa e juros pagos na guia de recolhimento do processo #{processo.pk}"
        f"{' (' + referencia + ')' if referencia else ''}, por pagamento após o vencimento. "
        "Designar o responsável pelo atraso antes de notificar."
    )
    return registrar_encargos_de_atraso(
        processo=processo, valor=valor, chave_origem=f"recolhimento:{recolhimento.pk}", descricao=descricao,
        usuario=usuario,
    )


def _conectar():
    try:
        sinais = importlib.import_module("apps.retencoes.sinais")
    except ModuleNotFoundError:
        return
    sinal = getattr(sinais, "encargos_de_atraso", None)
    if sinal is not None:
        sinal.connect(ao_registrar_encargos_de_atraso, dispatch_uid="valores_receber_encargos_de_atraso")


_conectar()
