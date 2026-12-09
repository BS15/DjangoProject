"""Sem sistema de processos (padrão): nada sai do GeCap e as demandas só entram à mão."""

from __future__ import annotations

from .base import ErroIntegracao
from .dtos import SaudeIntegracao


class SemSistemaProcessos:
    nome = "nenhum"
    ativo = False

    def listar_demandas(self, desde):
        return []

    def obter_demanda(self, demanda_id):
        return None

    def listar_processos_financeiros(self):
        return []

    def consultar_processo(self, identificador):
        return None

    def buscar_por_numero_gecap(self, numero_gecap):
        return None

    def verificar_conexao(self):
        return SaudeIntegracao(ok=True, mensagem="Sem sistema de processos configurado (SISTEMA_PROCESSOS_BACKEND).")

    def _indisponivel(self, *args, **kwargs):
        raise ErroIntegracao("Nenhum sistema de processos configurado.")

    baixar_documento = confirmar_aceite = devolver_demanda = registrar_processo = apensar = _indisponivel
    anexar_documento = registrar_parecer = consultar_parecer = _indisponivel
