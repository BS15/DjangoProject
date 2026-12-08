"""Leitura do acervo de casos (simulacao/acervo/).

O acervo é dado de configuração do órgão simulado (CRECI-SC): regras e valores específicos do
CRECI-SC ficam nos YAML, nunca no código. ``Acervo.gabarito`` é usado só pelo corretor.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

import yaml

ACERVO_PADRAO = Path(__file__).resolve().parent / "acervo"


def _ler(caminho: Path):
    return yaml.safe_load(caminho.read_text(encoding="utf-8")) or {}


def dinheiro(valor) -> Decimal:
    return Decimal(str(valor)).quantize(Decimal("0.01"))


@dataclass
class Documento:
    arquivo: str
    modelo: str
    campos: dict

    @property
    def caminho(self) -> str:
        return self.arquivo


@dataclass
class Caso:
    id: str
    titulo: str
    dados: dict

    @property
    def chegada(self) -> dict:
        return self.dados.get("chegada", {})

    @property
    def data_chegada(self) -> dt.date:
        return self.chegada.get("data")

    @property
    def destinatario(self) -> str | None:
        return self.chegada.get("para") or self.chegada.get("de")

    @property
    def tipo_pagamento(self) -> str:
        return self.dados.get("tipo_pagamento", "")

    @property
    def documentos(self) -> list[Documento]:
        return [Documento(d["arquivo"], d["modelo"], d.get("campos", {})) for d in self.dados.get("documentos", [])]

    @property
    def fluxo(self) -> str:
        tipo = self.tipo_pagamento
        if tipo == "VERBAS INDENIZATÓRIAS":
            return "verbas"
        if tipo == "SUPRIMENTO DE FUNDOS":
            return "suprimento"
        return "processo"


@dataclass
class Acervo:
    raiz: Path
    orgao: dict = field(default_factory=dict)
    pessoas: dict = field(default_factory=dict)
    credores: dict = field(default_factory=dict)
    contratos: dict = field(default_factory=dict)
    parametros: dict = field(default_factory=dict)
    casos: dict[str, Caso] = field(default_factory=dict)
    defeitos: dict = field(default_factory=dict)
    gabarito: dict = field(default_factory=dict)

    @classmethod
    def carregar(cls, raiz: Path | str | None = None) -> Acervo:
        raiz = Path(raiz) if raiz else ACERVO_PADRAO
        mundo = raiz / "mundo"
        acervo = cls(
            raiz=raiz,
            orgao=_ler(mundo / "orgao.yaml")["orgao"],
            pessoas=_ler(mundo / "pessoas.yaml")["pessoas"],
            credores=_ler(mundo / "credores.yaml")["credores"],
            contratos=_ler(mundo / "contratos.yaml")["contratos"],
            parametros=_ler(mundo / "parametros.yaml"),
            defeitos=_ler(raiz / "defeitos.yaml").get("defeitos", {}),
            gabarito=_ler(raiz / "gabarito" / "gabarito.yaml"),
        )
        for arquivo in sorted((raiz / "casos").glob("*.yaml")):
            dados = _ler(arquivo)
            acervo.casos[dados["id"]] = Caso(dados["id"], dados.get("titulo", ""), dados)
        return acervo

    def selecionar(self, ids: list[str] | None) -> list[Caso]:
        if not ids:
            return list(self.casos.values())
        faltando = [i for i in ids if i not in self.casos]
        if faltando:
            raise KeyError(f"Casos inexistentes no acervo: {', '.join(faltando)}")
        return [self.casos[i] for i in ids]

    def credor_por_documento(self, cpf_cnpj: str) -> str | None:
        """Chave do credor (ou pessoa) com este CNPJ/CPF no mundo simulado."""
        for chave, credor in self.credores.items():
            if credor.get("cnpj") == cpf_cnpj:
                return chave
        for chave, pessoa in self.pessoas.items():
            if pessoa.get("cpf") == cpf_cnpj:
                return chave
        return None


def _sem_acento(texto: str) -> str:
    import unicodedata

    return "".join(c for c in unicodedata.normalize("NFD", str(texto or "")) if unicodedata.category(c) != "Mn").lower()


def resposta_do_mundo(caso: Caso | None, pedido: str) -> tuple[str, dict] | None:
    """O "mundo externo" responde a um pedido feito em texto livre (e-mail, telefone).

    Procura em ``respostas_do_mundo`` do caso um gatilho cujas palavras (ex.: "se_pedirem_certidao_atualizada"
    → certidao, atualizada) aparecem no pedido. Devolve (contato, resposta) ou None.
    """
    if caso is None:
        return None
    palavras_pedido = set(_sem_acento(pedido).replace(",", " ").replace(".", " ").replace("/", " ").split())
    for contato, respostas in (caso.dados.get("respostas_do_mundo") or {}).items():
        for gatilho, resposta in (respostas or {}).items():
            palavras = {p for p in _sem_acento(gatilho).split("_") if len(p) > 4 and p not in ("pedirem", "ligarem")}
            if palavras & palavras_pedido:
                return contato, resposta
    return None
