"""Definições de workflow: leitura de YAML, aplicação de overlays e validação estrutural.

Formato da definição (resumo; referência completa no plano, seção 4.2):

    workflow: processo_pagamento
    versao: 1
    modelo: pagamentos.Processo
    papeis:
      ordenador_despesa: {descricao: "...", grupos: ["ORDENADOR(A) DE DESPESA"], permissoes: []}
    paineis:                       # telas de trabalho que agrupam estados (plano, seção 4.10.2)
      <codigo>: {titulo, estados: [...], papel, url, icone, secao, menu}
    estados:
      <codigo>: {rotulo, inicial, entrada, final, bloqueio, selado, marco, fila, tela, cor, etiquetas}
                                   # entrada: estado em que um registro também pode nascer
                                   # etiquetas: nomes livres que o código consulta em vez do código
                                   #   do estado (ex.: [pre_autorizacao]); ver Definicao.estados_com_etiqueta
    transicoes:
      <codigo>:
        de: <estado> | [<estado>, ...] | "*"     # "*": todos os estados NÃO finais
        para: <estado>
        papel: <papel>
        acao: <nome>               # nome pelo qual o código chama a transição (padrão: o próprio código)
        rotulo, quando, guardas, efeitos, exige_justificativa, em_lote, confirmacao, formulario
        automatica: true           # só o sistema a executa (efeito de outro fluxo); dispensa papel

Overlay (arquivo ``*.override.yaml``):

    base: processo_pagamento@1
    versao: 1
    adicionar_estados / alterar_estados / remover_estados
    adicionar_transicoes / alterar_transicoes / remover_transicoes
    adicionar_guardas: {<transicao>: [ {<guarda>: {params}} ]}
    adicionar_paineis / alterar_paineis / remover_paineis
    papeis: {<papel>: {grupos, permissoes, cargo_assinatura}}   # substitui o mapeamento
"""

from __future__ import annotations

import copy
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .excecoes import DefinicaoInvalida
from .registro import CATALOGO

BLOQUEIOS = ("nenhum", "formulario", "somente_documentos", "total")
TIPOS_CAMPO = ("texto", "texto_longo", "data", "valor", "escolha", "booleano", "anexo")
TODOS = "*"
CORES = ("primary", "secondary", "success", "danger", "warning", "info", "dark")


# ---------------------------------------------------------------------------
# Estruturas
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Referencia:
    """Uso de um bloco do catálogo na definição: nome + parâmetros (+ exceções, para guardas)."""

    nome: str
    params: dict
    exceto_se: tuple[Referencia, ...] = ()


@dataclass(frozen=True)
class CampoFormulario:
    """Campo declarado em ``formulario:`` de uma transição (preenchido na tela de decisão)."""

    nome: str
    tipo: str
    obrigatorio: bool = False
    rotulo: str = ""
    opcoes: tuple[str, ...] = ()
    tipo_documento: str = ""  # para tipo "anexo"


@dataclass(frozen=True)
class Estado:
    """Estado do workflow e as propriedades que o resto do sistema consulta."""

    codigo: str
    rotulo: str
    inicial: bool = False
    entrada: bool = False
    final: bool = False
    bloqueio: str = "nenhum"
    selado: bool = False
    marco: str | None = None
    fila: dict | None = None
    tela: str | None = None
    cor: str | None = None
    etiquetas: tuple[str, ...] = ()


@dataclass(frozen=True)
class Transicao:
    """Transição declarada: de onde, para onde, por quem, sob quais condições e guardas."""

    codigo: str
    origens: tuple[str, ...]
    destino: str
    papel: str
    rotulo: str = ""
    quando: tuple[Referencia, ...] = ()
    guardas: tuple[Referencia, ...] = ()
    efeitos: tuple[Referencia, ...] = ()
    exige_justificativa: bool = False
    em_lote: bool = False
    confirmacao: str | None = None
    formulario: tuple[CampoFormulario, ...] = ()
    automatica: bool = False
    # Nome pelo qual telas e serviços pedem a transição (``Definicao.transicao_por_acao``). Permite
    # renomear o código no YAML sem quebrar a tela que a aciona.
    acao: str = ""
    # Declarada com ``de: "*"``: ``origens`` já vem expandida para os estados não finais.
    curinga: bool = False

    def parte_de(self, estado: str) -> bool:
        """Indica se a transição pode partir de ``estado``."""
        return estado in self.origens


@dataclass(frozen=True)
class Papel:
    """Papel funcional e seu mapeamento para grupos/permissões da instalação."""

    codigo: str
    descricao: str = ""
    grupos: tuple[str, ...] = ()
    permissoes: tuple[str, ...] = ()
    cargo_assinatura: str = ""
    # Qualquer usuário autenticado tem o papel; quem pode agir sobre qual registro é decidido pela
    # tela (ex.: o beneficiário só alcança a própria prestação de contas).
    qualquer_usuario: bool = False


@dataclass(frozen=True)
class Painel:
    """Tela de trabalho sobre um ou mais estados: fila, contador e entrada na navegação.

    ``papel`` decide quem vê o painel (permissões/grupos do papel; papel sem nenhum dos dois =
    qualquer usuário autenticado, com o filtro de acesso feito pela própria tela). ``url`` é o nome
    de rota da tela. ``menu: false`` mantém o painel fora da navegação (telas abertas a partir de
    outra, como lançamento bancário).
    """

    codigo: str
    titulo: str
    estados: tuple[str, ...]
    papel: str
    url: str = ""
    icone: str = ""
    secao: str = ""
    menu: bool = True


@dataclass
class Definicao:
    """Workflow carregado e validado. Imutável na prática depois de construído."""

    nome: str
    versao: str
    modelo: str
    estados: dict[str, Estado]
    transicoes: dict[str, Transicao]
    papeis: dict[str, Papel]
    origem_arquivos: list[str] = field(default_factory=list)
    paineis: dict[str, Painel] = field(default_factory=dict)

    @property
    def estado_inicial(self) -> Estado:
        return next(e for e in self.estados.values() if e.inicial)

    @property
    def estados_de_entrada(self) -> list[Estado]:
        """Estados em que um registro pode nascer: o inicial e os marcados com ``entrada``."""
        return [e for e in self.estados.values() if e.inicial or e.entrada]

    def estado_por_rotulo(self, rotulo: str) -> Estado | None:
        """Estado cujo rótulo é ``rotulo`` (sem diferenciar maiúsculas); ponte com o status gravado."""
        alvo = (rotulo or "").strip().upper()
        return next((e for e in self.estados.values() if e.rotulo.upper() == alvo), None)

    def estados_com_marco(self, marco: str) -> list[Estado]:
        return [e for e in self.estados.values() if e.marco == marco]

    def transicoes_de(self, estado: str) -> list[Transicao]:
        return [t for t in self.transicoes.values() if t.parte_de(estado)]

    def estados_com_etiqueta(self, etiqueta: str) -> tuple[str, ...]:
        """Códigos dos estados marcados com ``etiqueta``, na ordem da definição."""
        return tuple(c for c, e in self.estados.items() if etiqueta in e.etiquetas)

    def estados_selados(self) -> tuple[str, ...]:
        return tuple(c for c, e in self.estados.items() if e.selado)

    def transicao_por_acao(self, acao: str, estado: str | None = None) -> Transicao | None:
        """Transição que o código chama por ``acao`` (campo ``acao:`` ou, sem ele, o próprio código).

        Com ``estado``, só a que parte dele (várias transições podem ter a mesma ação a partir de
        origens diferentes; a validação impede duas da mesma ação saindo do mesmo estado).
        """
        return next((t for t in self.transicoes.values()
                     if t.acao == acao and (estado is None or t.parte_de(estado))), None)

    def transicoes_por_acao(self, acao: str) -> list[Transicao]:
        return [t for t in self.transicoes.values() if t.acao == acao]

    def origens_da_acao(self, acao: str) -> tuple[str, ...]:
        """Estados de onde parte alguma transição com essa ação (vazio se a ação não existe)."""
        vistos: dict[str, None] = {}
        for t in self.transicoes_por_acao(acao):
            vistos.update(dict.fromkeys(t.origens))
        return tuple(vistos)

    def destinos_da_acao(self, acao: str) -> tuple[str, ...]:
        return tuple(dict.fromkeys(t.destino for t in self.transicoes_por_acao(acao)))

    def paineis_da_rota(self, rota: str) -> list[Painel]:
        """Painéis cuja ``url`` é a rota informada (é assim que uma tela especializada acha seus estados)."""
        return [p for p in self.paineis.values() if p.url == rota]

    def caminho_principal(self) -> list[Estado]:
        """Sequência seguindo a primeira transição de avanço de cada estado (para diagramas)."""
        vistos, seq, atual = set(), [], self.estado_inicial
        while atual and atual.codigo not in vistos:
            vistos.add(atual.codigo)
            seq.append(atual)
            proximas = [t for t in self.transicoes_de(atual.codigo)
                        if not t.curinga and t.destino not in vistos]
            atual = self.estados[proximas[0].destino] if proximas else None
        return seq


# ---------------------------------------------------------------------------
# Leitura
# ---------------------------------------------------------------------------

def ler_yaml(caminho: Path | str) -> dict:
    with open(caminho, encoding="utf-8") as arquivo:
        dados = yaml.safe_load(arquivo) or {}
    if not isinstance(dados, dict):
        raise DefinicaoInvalida(str(caminho), ["o arquivo deve conter um mapeamento YAML"])
    return dados


def _como_lista(valor) -> list:
    if valor is None:
        return []
    return valor if isinstance(valor, list) else [valor]


def _referencias(bruto, contexto: str, erros: list[str]) -> tuple[Referencia, ...]:
    refs = []
    for item in _como_lista(bruto):
        if isinstance(item, str):
            item = {item: {}}
        if not isinstance(item, dict):
            erros.append(f"{contexto}: item inválido {item!r}")
            continue
        exceto = item.get("exceto_se")
        nomes = [k for k in item if k != "exceto_se"]
        if len(nomes) != 1:
            erros.append(f"{contexto}: cada item deve ter exatamente um bloco, recebido {nomes}")
            continue
        nome = nomes[0]
        params = item[nome] or {}
        if not isinstance(params, dict):
            erros.append(f"{contexto}: parâmetros de '{nome}' devem ser um mapeamento")
            continue
        refs.append(Referencia(nome, dict(params), _referencias(exceto, f"{contexto} > exceto_se", erros)))
    return tuple(refs)


def _formulario(bruto, contexto: str, erros: list[str]) -> tuple[CampoFormulario, ...]:
    campos = []
    for item in _como_lista(bruto):
        if not isinstance(item, dict):
            erros.append(f"{contexto}: campo inválido {item!r}")
            continue
        if "anexo" in item:
            campos.append(CampoFormulario(
                nome=item.get("campo") or f"anexo_{len(campos)}", tipo="anexo",
                obrigatorio=bool(item.get("obrigatorio", False)), rotulo=item.get("rotulo", item["anexo"]),
                tipo_documento=item["anexo"],
            ))
            continue
        nome, tipo = item.get("campo"), item.get("tipo", "texto")
        if not nome:
            erros.append(f"{contexto}: campo sem 'campo'")
            continue
        if tipo not in TIPOS_CAMPO:
            erros.append(f"{contexto}: tipo de campo '{tipo}' inválido (válidos: {', '.join(TIPOS_CAMPO)})")
        opcoes = tuple(str(o) for o in _como_lista(item.get("opcoes")))
        if tipo == "escolha" and not opcoes:
            erros.append(f"{contexto}: campo '{nome}' do tipo escolha precisa de 'opcoes'")
        campos.append(CampoFormulario(nome, tipo, bool(item.get("obrigatorio", False)),
                                      item.get("rotulo", nome), opcoes))
    return tuple(campos)


def construir(dados: dict, *, origem: str = "<memória>") -> Definicao:
    """Constrói e valida uma ``Definicao`` a partir do dicionário já mesclado."""
    erros: list[str] = []
    nome = dados.get("workflow") or ""
    if not nome:
        erros.append("campo 'workflow' ausente")
    versao = str(dados.get("versao", "")).strip()
    if not versao:
        erros.append("campo 'versao' ausente")

    papeis = {}
    for codigo, bruto in (dados.get("papeis") or {}).items():
        bruto = bruto or {}
        papeis[codigo] = Papel(
            codigo, bruto.get("descricao", ""), tuple(_como_lista(bruto.get("grupos"))),
            tuple(_como_lista(bruto.get("permissoes"))), bruto.get("cargo_assinatura", ""),
            bool(bruto.get("qualquer_usuario", False)),
        )

    estados = {}
    for codigo, bruto in (dados.get("estados") or {}).items():
        bruto = bruto or {}
        bloqueio = bruto.get("bloqueio", "nenhum")
        if bloqueio not in BLOQUEIOS:
            erros.append(f"estado '{codigo}': bloqueio '{bloqueio}' inválido (válidos: {', '.join(BLOQUEIOS)})")
        fila = bruto.get("fila")
        if fila is True:
            fila = {}
        estados[codigo] = Estado(
            codigo=codigo, rotulo=bruto.get("rotulo", codigo), inicial=bool(bruto.get("inicial")), entrada=bool(bruto.get("entrada")),
            final=bool(bruto.get("final")), bloqueio=bloqueio, selado=bool(bruto.get("selado")),
            marco=bruto.get("marco"), fila=fila, tela=bruto.get("tela"), cor=bruto.get("cor"),
            etiquetas=tuple(str(x) for x in _como_lista(bruto.get("etiquetas"))),
        )

    transicoes = {}
    for codigo, bruto in (dados.get("transicoes") or {}).items():
        bruto = bruto or {}
        ctx = f"transição '{codigo}'"
        origens = tuple(_como_lista(bruto.get("de")))
        curinga = TODOS in origens
        if curinga:
            # "*" vale para todo estado não final (um estado final nunca é reaberto pelo curinga).
            extras = [o for o in origens if o != TODOS]
            origens = tuple(dict.fromkeys([c for c, e in estados.items() if not e.final] + extras))
        transicoes[codigo] = Transicao(
            codigo=codigo, origens=origens, destino=bruto.get("para", ""), papel=bruto.get("papel", ""),
            rotulo=bruto.get("rotulo", codigo.replace("_", " ").capitalize()),
            quando=_referencias(bruto.get("quando"), f"{ctx} > quando", erros),
            guardas=_referencias(bruto.get("guardas"), f"{ctx} > guardas", erros),
            efeitos=_referencias(bruto.get("efeitos"), f"{ctx} > efeitos", erros),
            exige_justificativa=bool(bruto.get("exige_justificativa")), em_lote=bool(bruto.get("em_lote")),
            confirmacao=bruto.get("confirmacao"),
            formulario=_formulario(bruto.get("formulario"), f"{ctx} > formulario", erros),
            automatica=bool(bruto.get("automatica")),
            acao=str(bruto.get("acao") or codigo), curinga=curinga,
        )

    paineis = {}
    for codigo, bruto in (dados.get("paineis") or {}).items():
        bruto = bruto or {}
        paineis[codigo] = Painel(
            codigo=codigo, titulo=bruto.get("titulo", codigo), estados=tuple(_como_lista(bruto.get("estados"))),
            papel=bruto.get("papel", ""), url=bruto.get("url", ""), icone=bruto.get("icone", ""),
            secao=bruto.get("secao", ""), menu=bool(bruto.get("menu", True)),
        )

    modelo = dados.get("modelo", "")
    if isinstance(modelo, list):  # workflow compartilhado por vários modelos
        modelo = ", ".join(str(m) for m in modelo)
    definicao = Definicao(nome, versao, modelo, estados, transicoes, papeis, [origem], paineis)
    erros += validar(definicao)
    if erros:
        raise DefinicaoInvalida(f"{nome or origem}@{versao or '?'}", erros)
    return definicao


# ---------------------------------------------------------------------------
# Overlays
# ---------------------------------------------------------------------------

def aplicar_overlay(base: dict, overlay: dict, *, origem: str = "<overlay>") -> dict:
    """Mescla um overlay sobre os dados brutos da definição base. Não valida (``construir`` valida)."""
    erros = []
    resultado = copy.deepcopy(base)
    estados = resultado.setdefault("estados", {})
    transicoes = resultado.setdefault("transicoes", {})

    for codigo, dados in (overlay.get("adicionar_estados") or {}).items():
        if codigo in estados:
            erros.append(f"adicionar_estados: '{codigo}' já existe (use alterar_estados)")
        estados[codigo] = dados or {}
    for codigo, mudancas in (overlay.get("alterar_estados") or {}).items():
        if codigo not in estados:
            erros.append(f"alterar_estados: estado '{codigo}' não existe")
            continue
        estados[codigo] = {**(estados[codigo] or {}), **(mudancas or {})}
    for codigo in _como_lista(overlay.get("remover_estados")):
        if codigo not in estados:
            erros.append(f"remover_estados: estado '{codigo}' não existe")
        elif (estados[codigo] or {}).get("inicial"):
            erros.append(f"remover_estados: '{codigo}' é o estado inicial e não pode ser removido")
        else:
            del estados[codigo]

    for codigo, dados in (overlay.get("adicionar_transicoes") or {}).items():
        if codigo in transicoes:
            erros.append(f"adicionar_transicoes: '{codigo}' já existe (use alterar_transicoes)")
        transicoes[codigo] = dados or {}
    for codigo, mudancas in (overlay.get("alterar_transicoes") or {}).items():
        if codigo not in transicoes:
            erros.append(f"alterar_transicoes: transição '{codigo}' não existe")
            continue
        transicoes[codigo] = {**(transicoes[codigo] or {}), **(mudancas or {})}
    for codigo in _como_lista(overlay.get("remover_transicoes")):
        if codigo not in transicoes:
            erros.append(f"remover_transicoes: transição '{codigo}' não existe")
        else:
            del transicoes[codigo]
    for codigo, extras in (overlay.get("adicionar_guardas") or {}).items():
        if codigo not in transicoes:
            erros.append(f"adicionar_guardas: transição '{codigo}' não existe")
            continue
        transicoes[codigo] = dict(transicoes[codigo] or {})
        transicoes[codigo]["guardas"] = _como_lista(transicoes[codigo].get("guardas")) + _como_lista(extras)

    paineis = resultado.setdefault("paineis", {})
    for codigo, dados in (overlay.get("adicionar_paineis") or {}).items():
        if codigo in paineis:
            erros.append(f"adicionar_paineis: '{codigo}' já existe (use alterar_paineis)")
        paineis[codigo] = dados or {}
    for codigo, mudancas in (overlay.get("alterar_paineis") or {}).items():
        if codigo not in paineis:
            erros.append(f"alterar_paineis: painel '{codigo}' não existe")
            continue
        paineis[codigo] = {**(paineis[codigo] or {}), **(mudancas or {})}
    for codigo in _como_lista(overlay.get("remover_paineis")):
        if codigo not in paineis:
            erros.append(f"remover_paineis: painel '{codigo}' não existe")
        else:
            del paineis[codigo]
    # Painéis que apontam para estados removidos pelo overlay perdem esses estados.
    for dados in paineis.values():
        if dados and "estados" in dados:
            dados["estados"] = [e for e in _como_lista(dados["estados"]) if e in estados]

    papeis = resultado.setdefault("papeis", {})
    for codigo, mapeamento in (overlay.get("papeis") or {}).items():
        papeis[codigo] = {**(papeis.get(codigo) or {}), **(mapeamento or {})}

    if erros:
        raise DefinicaoInvalida(f"{base.get('workflow')} + {origem}", erros)
    if overlay.get("versao") is not None:
        resultado["versao"] = f"{base.get('versao')}+{Path(origem).name.split('.')[0]}.{overlay['versao']}"
    return resultado


def aplicar_papeis(base: dict, papeis_instalacao: dict) -> dict:
    """Aplica o mapeamento papel → grupos/permissões/cargo da instalação (``papeis.yaml``)."""
    resultado = copy.deepcopy(base)
    papeis = resultado.setdefault("papeis", {})
    for codigo, mapeamento in (papeis_instalacao or {}).items():
        if codigo in papeis:
            papeis[codigo] = {**(papeis[codigo] or {}), **(mapeamento or {})}
    return resultado


# ---------------------------------------------------------------------------
# Validação
# ---------------------------------------------------------------------------

def _validar_referencias(refs, catalogo: dict, tipo: str, ctx: str) -> list[str]:
    erros = []
    for ref in refs:
        bloco = catalogo.get(ref.nome)
        if bloco is None:
            disponiveis = ", ".join(sorted(catalogo)) or "nenhum"
            erros.append(f"{ctx}: {tipo} '{ref.nome}' não registrada (disponíveis: {disponiveis})")
            continue
        erros += [f"{ctx}: {e}" for e in bloco.validar_parametros(ref.params)]
        erros += _validar_referencias(ref.exceto_se, CATALOGO.condicoes, "condição", f"{ctx} > exceto_se")
    return erros


def _alcancaveis(definicao: Definicao, inicio: str, evitar: set[str] = frozenset()) -> set[str]:
    vistos, fila = {inicio}, deque([inicio])
    while fila:
        atual = fila.popleft()
        for t in definicao.transicoes.values():
            if not t.parte_de(atual):
                continue
            if t.destino in definicao.estados and t.destino not in vistos and t.destino not in evitar:
                vistos.add(t.destino)
                fila.append(t.destino)
    return vistos


def validar(definicao: Definicao) -> list[str]:
    """Todas as regras estruturais. Retorna mensagens de erro (vazia = válida)."""
    erros = []
    estados, transicoes = definicao.estados, definicao.transicoes

    if not estados:
        return ["nenhum estado declarado"]
    iniciais = [e.codigo for e in estados.values() if e.inicial]
    if len(iniciais) != 1:
        erros.append(f"deve haver exatamente um estado inicial (encontrados: {iniciais or 'nenhum'})")

    for e in estados.values():
        if e.cor and e.cor not in CORES:
            erros.append(f"estado '{e.codigo}': cor '{e.cor}' inválida (válidas: {', '.join(CORES)})")
        if e.entrada and e.final:
            erros.append(f"estado '{e.codigo}': estado final não pode ser de entrada")

    for p in definicao.paineis.values():
        ctx = f"painel '{p.codigo}'"
        if not p.estados:
            erros.append(f"{ctx}: 'estados' vazio")
        for codigo in p.estados:
            if codigo not in estados:
                erros.append(f"{ctx}: estado '{codigo}' não existe")
        if not p.papel:
            erros.append(f"{ctx}: 'papel' é obrigatório")
        elif p.papel not in definicao.papeis:
            erros.append(f"{ctx}: papel '{p.papel}' não declarado em 'papeis'")

    for t in transicoes.values():
        ctx = f"transição '{t.codigo}'"
        if not t.origens:
            erros.append(f"{ctx}: 'de' ausente")
        for o in t.origens:
            if o != TODOS and o not in estados:
                erros.append(f"{ctx}: estado de origem '{o}' não existe")
            elif o != TODOS and estados[o].final:
                erros.append(f"{ctx}: parte do estado final '{o}'")
        if t.destino not in estados:
            erros.append(f"{ctx}: estado de destino '{t.destino or '?'}' não existe")
        if not t.papel and not t.automatica:
            erros.append(f"{ctx}: 'papel' é obrigatório")
        elif t.papel and t.papel not in definicao.papeis:
            erros.append(f"{ctx}: papel '{t.papel}' não declarado em 'papeis'")
        erros += _validar_referencias(t.quando, CATALOGO.condicoes, "condição", f"{ctx} > quando")
        erros += _validar_referencias(t.guardas, CATALOGO.guardas, "guarda", f"{ctx} > guardas")
        erros += _validar_referencias(t.efeitos, CATALOGO.efeitos, "efeito", f"{ctx} > efeitos")
        if t.acao != t.codigo and t.acao in transicoes:
            erros.append(f"{ctx}: ação '{t.acao}' é o código de outra transição")
        for outra in transicoes.values():
            if outra.codigo < t.codigo and outra.acao == t.acao and set(outra.origens) & set(t.origens):
                erros.append(f"{ctx}: ação '{t.acao}' repetida em '{outra.codigo}' a partir do mesmo estado")
        nomes = [c.nome for c in t.formulario]
        if len(nomes) != len(set(nomes)):
            erros.append(f"{ctx}: campos de formulário repetidos")
        if t.automatica and (t.formulario or t.exige_justificativa or t.em_lote):
            erros.append(f"{ctx}: transição automática não tem formulário, justificativa nem lote")

    if erros or len(iniciais) != 1:
        return erros  # as verificações de grafo abaixo dependem das referências válidas

    inicial = iniciais[0]
    alcancaveis = _alcancaveis(definicao, inicial)
    inalcancaveis = sorted(set(estados) - alcancaveis)
    if inalcancaveis:
        erros.append(f"estados inalcançáveis a partir de '{inicial}': {', '.join(inalcancaveis)}")

    for e in estados.values():
        if not e.final and not definicao.transicoes_de(e.codigo):
            erros.append(f"estado '{e.codigo}' não é final e não tem transição de saída (beco sem saída)")

    marcos_presentes = {e.marco for e in estados.values() if e.marco}
    faltando = CATALOGO.marcos_obrigatorios.get(definicao.nome, set()) - marcos_presentes
    if faltando:
        erros.append(f"marcos obrigatórios ausentes: {', '.join(sorted(faltando))}")

    for marco, anteriores in CATALOGO.precedencia_marcos.get(definicao.nome, {}).items():
        alvos = {e.codigo for e in definicao.estados_com_marco(marco)}
        if not alvos:
            continue
        for anterior in anteriores:
            evitar = {e.codigo for e in definicao.estados_com_marco(anterior)}
            atalho = set()
            for entrada in definicao.estados_de_entrada:
                if entrada.codigo not in evitar:
                    atalho |= _alcancaveis(definicao, entrada.codigo, evitar) & alvos
            atalho = sorted(atalho)
            if atalho:
                erros.append(
                    f"precedência de marcos violada: é possível chegar a {', '.join(atalho)} "
                    f"(marco '{marco}') sem passar por um estado com marco '{anterior}'"
                )
    return erros
