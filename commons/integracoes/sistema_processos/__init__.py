"""Adaptador do sistema de processos da instituição (genérico; a implementação 1Doc vive em ``umdoc.py``).

Uso: ``from commons.integracoes.sistema_processos import obter_backend``. O backend vem de
``SISTEMA_PROCESSOS_BACKEND`` (padrão: ``SemSistemaProcessos``, nada sai do GeCap).
"""

from .backend import obter_backend
from .base import ErroIntegracao, ErroTemporario, SistemaProcessos
from .dtos import (
    DemandaExterna,
    DocumentoExterno,
    DocumentoSaida,
    ParecerConselho,
    ProtocoloExterno,
    RegistroExterno,
    RegistroProcesso,
    SaudeIntegracao,
    SituacaoParecer,
)

__all__ = [
    "DemandaExterna",
    "DocumentoExterno",
    "DocumentoSaida",
    "ErroIntegracao",
    "ErroTemporario",
    "ParecerConselho",
    "ProtocoloExterno",
    "RegistroExterno",
    "RegistroProcesso",
    "SaudeIntegracao",
    "SistemaProcessos",
    "SituacaoParecer",
    "obter_backend",
]
