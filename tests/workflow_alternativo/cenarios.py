"""Carga dos cenários de workflow alternativo (tests/workflow_alternativo/definicoes/<cenario>/).

Cada cenário é montado num diretório temporário com as definições de verbas e prestação de
contas do repositório (inalteradas) e a definição alternativa do processo de pagamento; o
cenário com overlay usa a base do repositório e o diretório ``overlay/`` do cenário.
"""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

from django.conf import settings

from commons.workflow.carregador import carregar

DEFINICOES = Path(__file__).parent / "definicoes"
CENARIOS = ["simplificado", "renomeado", "condicional_correcao", "analise_paralela", "versao2", "dupla_alcada_overlay"]
OUTROS_WORKFLOWS = (
    "verba_indenizatoria.yaml", "prestacao_contas.yaml", "suprimento_fundos.yaml", "prestacao_suprimento.yaml",
)


def montar(cenario: str):
    """Retorna ``(repositorio, falhas)`` do cenário."""
    base = Path(settings.BASE_DIR) / "workflows"
    destino = Path(tempfile.mkdtemp(prefix=f"wf_{cenario}_"))
    for nome in OUTROS_WORKFLOWS:
        shutil.copy(base / nome, destino / nome)
    pasta = DEFINICOES / cenario
    overlay = pasta / "overlay"
    if overlay.exists():
        shutil.copy(base / "processo_pagamento.yaml", destino)
    for arquivo in pasta.glob("*.yaml"):
        shutil.copy(arquivo, destino)
    try:
        return carregar([destino], overlay if overlay.exists() else Path("/nao/existe"))
    finally:
        shutil.rmtree(destino, ignore_errors=True)
