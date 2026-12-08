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

    def data_do_empenho(self, hoje: dt.date) -> dt.date:
        """Data da nota de empenho: prévia à despesa (Lei 4.320, art. 60), como o órgão faz de verdade.

        Contrato: empenho estimativo/global no 1º dia útil do ano. Compra ou serviço avulso: uma semana antes do
        documento mais antigo do caso (ordem de compra, nota). Nunca antes do ano corrente nem depois de hoje.
        """
        inicio_do_ano = dt.date(hoje.year, 1, 2)
        while inicio_do_ano.weekday() >= 5:
            inicio_do_ano += dt.timedelta(days=1)
        if self.dados.get("contrato"):
            return min(inicio_do_ano, hoje)
        datas = [v for d in self.documentos for k, v in d.campos.items()
                 if k in ("data", "data_emissao") and isinstance(v, dt.date)]
        if not datas:
            return hoje
        return min(max(min(datas) - dt.timedelta(days=7), inicio_do_ano), hoje)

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
        # Um caso pode depender de outro (ex.: C12 só tem diária sobreposta se a do C09 existir): o caso
        # exigido entra na rodada, antes do que depende dele.
        escolhidos: list[str] = []
        for i in ids:
            for requerido in self.casos[i].dados.get("requer") or []:
                if requerido not in escolhidos and requerido not in ids:
                    escolhidos.append(requerido)
            escolhidos.append(i)
        return [self.casos[i] for i in dict.fromkeys(escolhidos)]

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


def _radicais(texto: str) -> set[str]:
    """Radicais (6 letras) das palavras com mais de 4 letras: "cadastrado" e "cadastro" se encontram."""
    import re

    return {p[:6] for p in re.findall(r"[a-z0-9]+", _sem_acento(texto)) if len(p) > 4}


def _gatilho_radicais(gatilho: str) -> set[str]:
    """``se_<verbo>_<objeto>``: só o objeto conta (o verbo varia: pedirem, ligarem, comunicarem)."""
    partes = _sem_acento(gatilho).split("_")
    if partes and partes[0] == "se":
        partes = partes[2:]
    return _radicais(" ".join(partes))


def _identificadores_do_caso(caso: Caso) -> set[str]:
    """Números de nota, contrato e ordem de compra do caso, para saber de qual caso o pedido fala."""
    import re

    ids = {str(caso.dados.get("contrato") or "")}
    for doc in caso.dados.get("documentos") or []:
        campos = doc.get("campos") or {}
        ids.add(str(campos.get("numero") or ""))
    return {i for i in ids if i and re.search(r"\d", i)}


def contatos_atendidos(politica) -> set:
    """Gatilhos do mundo externo já atendidos para este agente (para não reenviar o mesmo anexo)."""
    if not hasattr(politica, "contatos_atendidos"):
        politica.contatos_atendidos = set()
    return politica.contatos_atendidos


def responder_contato(casos, quem: str, assunto: str, entregues: set | None = None):
    """O mundo externo responde a um contato livre (``contatar``) de um agente.

    Só responde o contato procurado (``quem`` cita o nome do contato, ex.: "Climatiza SC") e só um
    gatilho cujo objeto aparece no pedido. Quando o pedido cita a nota ou o contrato de um caso, só
    esse caso responde. Um gatilho já atendido responde que o documento já foi enviado, sem repetir o
    anexo. Antes, qualquer pedido com "boleto" recebia o boleto do C02, para qualquer empresa (achado
    da rodada C02-C16 de 08/12). Devolve [(caso, contato, gatilho, resposta)], vazia se ninguém responde.
    """
    radicais_quem = _radicais(quem)
    pedido = f"{quem} {assunto}"
    radicais_pedido = _radicais(pedido)
    texto_pedido = _sem_acento(pedido)
    candidatos = []
    for caso in casos:
        for contato, respostas in (caso.dados.get("respostas_do_mundo") or {}).items():
            if not (_radicais(contato.replace("_", " ")) & radicais_quem):
                continue
            for gatilho, resposta in (respostas or {}).items():
                if _gatilho_radicais(gatilho) & radicais_pedido:
                    candidatos.append((caso, contato, gatilho, resposta))
    citados = [c for c in candidatos if any(i.lower() in texto_pedido for i in _identificadores_do_caso(c[0]))]
    candidatos = citados or candidatos
    if not candidatos:
        return []
    # Um pedido pode cobrir vários gatilhos do mesmo contato no mesmo caso (ex.: boleto e certidão).
    caso, contato = candidatos[0][0], candidatos[0][1]
    respostas = []
    for c_caso, c_contato, gatilho, resposta in candidatos:
        if c_caso is not caso or c_contato != contato:
            continue
        if entregues is not None:
            chave = (caso.id, contato, gatilho)
            if chave in entregues:
                resposta = {"resposta": "Já enviamos esse documento; confira o que mandamos antes."}
            entregues.add(chave)
        respostas.append((caso, contato, gatilho, resposta))
    return respostas
