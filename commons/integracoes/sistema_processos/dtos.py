"""Objetos trocados com o sistema de processos (imutáveis). Nenhum nome de produto aqui."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal


@dataclass(frozen=True)
class DocumentoExterno:
    """Documento de uma demanda no sistema externo (o conteúdo vem por ``baixar_documento``)."""

    id: str
    nome: str
    sha256: str = ""


@dataclass(frozen=True)
class DemandaExterna:
    id: str
    protocolo: str
    assunto: str
    remetente: str
    setor_origem: str = ""
    recebida_em: date | None = None
    documentos: tuple[DocumentoExterno, ...] = ()
    metadados: dict = field(default_factory=dict)
    reenvio: bool = False  # o remetente corrigiu uma demanda devolvida (mesmo id)


@dataclass(frozen=True)
class DocumentoSaida:
    nome: str
    conteudo: bytes
    sha256: str
    descricao: str = ""


@dataclass(frozen=True)
class RegistroProcesso:
    """Registro do processo concluído no setor financeiro (seção 6.1)."""

    numero_gecap: str
    uuid: str
    assunto: str
    pdf: DocumentoSaida
    manifesto: tuple[dict, ...]
    credor_nome: str
    credor_documento: str
    valor_bruto: Decimal
    valor_liquido: Decimal
    data_pagamento: date | None
    data_vencimento: date | None
    tipo_pagamento: str
    situacao: str
    url_gecap: str = ""
    protocolo_origem: str = ""  # demanda que veio do sistema externo: registra no MESMO processo
    chave_idempotencia: str = ""
    metadados: dict = field(default_factory=dict)


@dataclass(frozen=True)
class ProtocoloExterno:
    identificador: str
    protocolo: str
    url: str = ""
    hash_registrado: str = ""


@dataclass(frozen=True)
class RegistroExterno:
    """Como o sistema externo vê um processo (conciliação)."""

    identificador: str
    protocolo: str
    numero_gecap: str
    situacao: str
    metadados: dict
    hash_documento: str = ""


@dataclass(frozen=True)
class ParecerConselho:
    reuniao: str
    periodo: str
    minuta: DocumentoSaida
    dossie: DocumentoSaida
    processos: tuple[dict, ...]  # [{"numero_gecap", "protocolo"}]
    chave_idempotencia: str = ""


@dataclass(frozen=True)
class SituacaoParecer:
    assinado: bool
    pdf_assinado: bytes | None = None
    numero: str = ""
    assinado_em: datetime | None = None


@dataclass(frozen=True)
class SaudeIntegracao:
    ok: bool
    mensagem: str
