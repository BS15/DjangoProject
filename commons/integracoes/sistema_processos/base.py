"""Contrato do adaptador do sistema de processos (seção 5.1 do plano)."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol, runtime_checkable

from .dtos import (
    DemandaExterna,
    DocumentoSaida,
    ParecerConselho,
    ProtocoloExterno,
    RegistroExterno,
    RegistroProcesso,
    SaudeIntegracao,
    SituacaoParecer,
)


class ErroIntegracao(Exception):
    """Falha que não se resolve repetindo (dado recusado, configuração errada)."""


class ErroTemporario(ErroIntegracao):
    """Falha passageira (fora do ar, tempo esgotado): o envio é repetido com espera crescente."""


@runtime_checkable
class SistemaProcessos(Protocol):
    nome: str
    ativo: bool  # False = nada é enfileirado nem recebido

    # Entrada
    def listar_demandas(self, desde: datetime | None) -> list[DemandaExterna]: ...
    def obter_demanda(self, demanda_id: str) -> DemandaExterna | None: ...
    def baixar_documento(self, demanda_id: str, documento_id: str) -> bytes: ...
    def confirmar_aceite(self, demanda_id: str, *, referencia_gecap: str, url_gecap: str) -> None: ...
    def devolver_demanda(self, demanda_id: str, *, justificativa: str) -> None: ...

    # Saída
    def buscar_por_numero_gecap(self, numero_gecap: str) -> ProtocoloExterno | None: ...
    def registrar_processo(self, registro: RegistroProcesso) -> ProtocoloExterno: ...
    def apensar(self, principal_id: str, demanda_id: str, *, referencia_gecap: str) -> None: ...
    def anexar_documento(self, identificador: str, documento: DocumentoSaida) -> None: ...
    def registrar_parecer(self, parecer: ParecerConselho) -> ProtocoloExterno: ...
    def consultar_parecer(self, identificador: str) -> SituacaoParecer: ...

    # Conciliação e operação
    def consultar_processo(self, identificador: str) -> RegistroExterno | None: ...
    def listar_processos_financeiros(self) -> list[RegistroExterno]: ...
    def verificar_conexao(self) -> SaudeIntegracao: ...
