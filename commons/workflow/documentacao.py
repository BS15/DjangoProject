"""Documentação gerada a partir das definições de workflow: diagramas Mermaid e tabelas de referência.

Os arquivos Markdown de ``docs/`` marcam trechos gerados com um par de comentários:

    <!-- workflow-doc:diagrama processo_pagamento -->
    ...conteúdo gerado...
    <!-- /workflow-doc -->

Tipos de trecho:

* ``diagrama <workflow>``: só o diagrama (``stateDiagram-v2``) da definição base.
* ``diagrama <workflow>@<instalacao>``: diagrama com o overlay de ``workflows/instalacoes/<instalacao>``.
* ``referencia <workflow>``: diagrama + tabelas de estados, transições, papéis e painéis, e as
  diferenças de cada instalação que tem overlay do workflow.
* ``indice``: tabela com todos os workflows carregados.
* ``catalogo``: guardas, condições e efeitos registrados, com onde cada um é usado.

``python manage.py workflow_documentar`` reescreve os trechos; com ``--verificar``, só aponta os
desatualizados (o teste ``commons/workflow/tests/test_documentacao.py`` roda a verificação em CI).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from django.conf import settings

from .carregador import carregar
from .definicao import Definicao, Referencia, Transicao
from .excecoes import DefinicaoInvalida

# Transição com mais origens que isto vira uma aresta única, a partir de um nó de "várias origens".
LIMITE_ORIGENS_NO_DIAGRAMA = 3

MARCADOR = re.compile(
    r"(<!-- workflow-doc:(?P<tipo>\w+)(?: (?P<alvo>[\w@.-]+))? -->\n)(?P<corpo>.*?)(<!-- /workflow-doc -->)",
    re.DOTALL,
)


# ---------------------------------------------------------------------------
# Carga das definições a documentar
# ---------------------------------------------------------------------------

@dataclass
class Acervo:
    """Definições base e, por instalação, as definições com overlay."""

    base: dict[str, Definicao]
    instalacoes: dict[str, dict[str, Definicao]]  # instalação -> workflow -> definição com overlay
    arquivos: dict[str, str]  # workflow -> arquivo YAML base (relativo à raiz)


def _dirs_instalacoes() -> list[Path]:
    raiz = Path(settings.BASE_DIR) / "workflows" / "instalacoes"
    return sorted(d for d in raiz.iterdir() if d.is_dir()) if raiz.exists() else []


def _relativo(caminho: str) -> str:
    try:
        return str(Path(caminho).resolve().relative_to(Path(settings.BASE_DIR).resolve()))
    except ValueError:
        return caminho


def carregar_acervo() -> Acervo:
    repo, falhas = carregar(sem_overlay=True)
    if falhas:
        raise falhas[0]
    base = {nome: repo.obter(nome) for nome in sorted(repo.vigentes)}
    arquivos = {nome: _relativo(d.origem_arquivos[0]) for nome, d in base.items()}
    instalacoes: dict[str, dict[str, Definicao]] = {}
    for pasta in _dirs_instalacoes():
        repo_inst, falhas = carregar(dir_overlay=pasta)
        if falhas:
            raise falhas[0]
        com_overlay = {nome: repo_inst.obter(nome) for nome in sorted(repo_inst.vigentes)
                       if "+" in repo_inst.vigentes[nome]}
        if com_overlay:
            instalacoes[pasta.name] = com_overlay
    return Acervo(base, instalacoes, arquivos)


def _definicao(acervo: Acervo, alvo: str) -> Definicao:
    nome, _, instalacao = alvo.partition("@")
    if instalacao:
        try:
            return acervo.instalacoes[instalacao][nome]
        except KeyError:
            raise DefinicaoInvalida(alvo, [f"instalação '{instalacao}' não tem overlay de '{nome}'"]) from None
    if nome not in acervo.base:
        raise DefinicaoInvalida(alvo, [f"workflow '{nome}' não existe"])
    return acervo.base[nome]


# ---------------------------------------------------------------------------
# Diagrama
# ---------------------------------------------------------------------------

def _id(codigo: str) -> str:
    return re.sub(r"\W", "_", codigo)


_ENTIDADES = {"#": "#35;", '"': "#quot;", ":": "#58;", ";": "#59;"}
_ESCAPES = re.compile(r'[#":;]')


def _texto(texto: str) -> str:
    """Escapa o que o Mermaid interpreta dentro de rótulos."""
    return _ESCAPES.sub(lambda m: _ENTIDADES[m.group(0)], str(texto).replace("\n", " "))


def _rotulo_transicao(t: Transicao) -> str:
    rotulo = t.rotulo
    if t.automatica:
        rotulo += " (automática)"
    return _texto(rotulo)


def _todas_nao_finais(defn: Definicao, t: Transicao) -> bool:
    nao_finais = {c for c, e in defn.estados.items() if not e.final and c != t.destino}
    return set(t.origens) - {t.destino} == nao_finais


def diagrama(defn: Definicao) -> str:
    """``stateDiagram-v2`` da definição, com estados pelo rótulo.

    Convenções: ``[*] -->`` marca o estado inicial e os de entrada; estados selados e finais têm
    classes próprias; transição com mais de ``LIMITE_ORIGENS_NO_DIAGRAMA`` origens parte de um nó
    tracejado que resume as origens (a lista completa está na tabela de transições).
    """
    linhas = ["stateDiagram-v2"]
    for e in defn.estados.values():
        linhas.append(f'    state "{_texto(e.rotulo)}" as {_id(e.codigo)}')
    inicial = defn.estado_inicial
    linhas.append(f"    [*] --> {_id(inicial.codigo)}")
    for e in defn.estados.values():
        if e.entrada and not e.inicial:
            linhas.append(f"    [*] --> {_id(e.codigo)} : entrada direta")
    agrupadas = []
    for t in defn.transicoes.values():
        origens = [o for o in t.origens if o != t.destino and not defn.estados[o].final]
        if len(origens) > LIMITE_ORIGENS_NO_DIAGRAMA:
            agrupadas.append((t, origens))
            continue
        for o in origens:
            linhas.append(f"    {_id(o)} --> {_id(t.destino)} : {_rotulo_transicao(t)}")
    for t, origens in agrupadas:
        no = f"origens_{_id(t.codigo)}"
        resumo = "Qualquer estado não final" if _todas_nao_finais(defn, t) else f"{len(origens)} estados"
        linhas.append(f'    state "{resumo}" as {no}')
        linhas.append(f"    {no} --> {_id(t.destino)} : {_rotulo_transicao(t)}")
    for e in defn.estados.values():
        if e.final:
            linhas.append(f"    {_id(e.codigo)} --> [*]")
    selados = [_id(c) for c, e in defn.estados.items() if e.selado and not e.final]
    finais = [_id(c) for c, e in defn.estados.items() if e.final]
    linhas.append("    classDef selado fill:#fff3cd,stroke:#b58900")
    linhas.append("    classDef final fill:#e9ecef,stroke:#495057,stroke-width:2px")
    linhas.append("    classDef varias_origens fill:#ffffff,stroke:#6c757d,stroke-dasharray:4 3")
    if selados:
        linhas.append(f"    class {','.join(selados)} selado")
    if finais:
        linhas.append(f"    class {','.join(finais)} final")
    if agrupadas:
        linhas.append(f"    class {','.join(f'origens_{_id(t.codigo)}' for t, _ in agrupadas)} varias_origens")
    return "\n".join(linhas)


def bloco_diagrama(defn: Definicao) -> str:
    return f"```mermaid\n{diagrama(defn)}\n```\n"


# ---------------------------------------------------------------------------
# Tabelas
# ---------------------------------------------------------------------------

def _celula(texto: str) -> str:
    return str(texto).replace("|", "\\|").replace("\n", " ")


def _valor_param(valor) -> str:
    if isinstance(valor, (list, tuple)):
        return "[" + ", ".join(str(v) for v in valor) + "]"
    if isinstance(valor, bool):
        return "true" if valor else "false"
    return str(valor)


def _ref(ref: Referencia) -> str:
    params = {k: v for k, v in ref.params.items() if k not in ("mensagem", "ligada_por")}
    texto = f"`{ref.nome}`"
    if params:
        texto += " (" + ", ".join(f"{k}: {_valor_param(v)}" for k, v in params.items()) + ")"
    if ref.params.get("ligada_por"):
        texto += f", ligada por `{ref.params['ligada_por']}`"
    if ref.exceto_se:
        texto += ", exceto se " + " e ".join(_ref(x) for x in ref.exceto_se)
    return texto


def _rotulos(defn: Definicao, codigos) -> str:
    if _todas_nao_finais_lista(defn, codigos):
        return "qualquer estado não final"
    return ", ".join(defn.estados[c].rotulo for c in codigos)


def _todas_nao_finais_lista(defn: Definicao, codigos) -> bool:
    nao_finais = [c for c, e in defn.estados.items() if not e.final]
    return len(nao_finais) > LIMITE_ORIGENS_NO_DIAGRAMA and set(codigos) == set(nao_finais)


def _propriedades_estado(e) -> str:
    props = []
    if e.inicial:
        props.append("inicial")
    if e.entrada:
        props.append("entrada")
    if e.final:
        props.append("final")
    if e.selado:
        props.append("selado")
    if e.bloqueio != "nenhum":
        props.append(f"bloqueio: {e.bloqueio}")
    return ", ".join(props) or "—"


def tabela_estados(defn: Definicao) -> str:
    paineis_por_estado: dict[str, list[str]] = {}
    for p in defn.paineis.values():
        for codigo in p.estados:
            paineis_por_estado.setdefault(codigo, []).append(p.codigo)
    linhas = ["| Estado (código) | Rótulo | Propriedades | Etiquetas | Painéis |", "|---|---|---|---|---|"]
    for e in defn.estados.values():
        etiquetas = ", ".join(f"`{x}`" for x in e.etiquetas) or "—"
        paineis = ", ".join(f"`{x}`" for x in paineis_por_estado.get(e.codigo, [])) or "—"
        linhas.append(f"| `{e.codigo}` | {_celula(e.rotulo)} | {_propriedades_estado(e)} | {etiquetas} | {paineis} |")
    return "\n".join(linhas) + "\n"


def _quem(t: Transicao) -> str:
    return "sistema (automática)" if t.automatica else f"`{t.papel}`"


def _opcoes(t: Transicao) -> str:
    opcoes = []
    if t.em_lote:
        opcoes.append("em lote")
    if t.exige_justificativa:
        opcoes.append("justificativa")
    if t.formulario:
        opcoes.append("formulário: " + ", ".join(c.nome for c in t.formulario))
    if t.confirmacao:
        opcoes.append("confirmação")
    return ", ".join(opcoes) or "—"


def tabela_transicoes(defn: Definicao) -> str:
    linhas = [
        "| Transição (ação) | De → Para | Quem | Condições e guardas | Efeitos | Opções |",
        "|---|---|---|---|---|---|",
    ]
    for t in defn.transicoes.values():
        nome = f"`{t.codigo}`" + (f" (ação `{t.acao}`)" if t.acao != t.codigo else "")
        regras = [f"quando {_ref(r)}" for r in t.quando] + [_ref(r) for r in t.guardas]
        efeitos = "<br>".join(_ref(r) for r in t.efeitos) or "—"
        rota = f"{_rotulos(defn, t.origens)} → {defn.estados[t.destino].rotulo}"
        linhas.append(
            f"| {nome}<br>{_celula(t.rotulo)} | {_celula(rota)} | {_quem(t)} | "
            f"{_celula('<br>'.join(regras)) or '—'} | {_celula(efeitos)} | {_opcoes(t)} |"
        )
    return "\n".join(linhas) + "\n"


def _quem_papel(p) -> str:
    partes = []
    if p.qualquer_usuario:
        partes.append("qualquer usuário autenticado (a tela filtra o registro)")
    if p.permissoes:
        partes.append("permissão " + ", ".join(f"`{x}`" for x in p.permissoes))
    if p.grupos:
        partes.append("grupo " + ", ".join(f"`{x}`" for x in p.grupos))
    if p.cargo_assinatura:
        partes.append(f"assina como {p.cargo_assinatura}")
    return "; ".join(partes) or "—"


def tabela_papeis(defn: Definicao) -> str:
    linhas = ["| Papel | Quem tem | Descrição |", "|---|---|---|"]
    for p in defn.papeis.values():
        linhas.append(f"| `{p.codigo}` | {_celula(_quem_papel(p))} | {_celula(p.descricao) or '—'} |")
    return "\n".join(linhas) + "\n"


def tabela_paineis(defn: Definicao) -> str:
    if not defn.paineis:
        return ""
    linhas = ["| Painel | Título | Estados | Papel | Tela (rota) |", "|---|---|---|---|---|"]
    for p in defn.paineis.values():
        tela = f"`{p.url}`" if p.url else "tela genérica de painel"
        if not p.menu:
            tela += " (fora do menu)"
        linhas.append(f"| `{p.codigo}` | {_celula(p.titulo)} | {_celula(_rotulos(defn, p.estados))} | "
                      f"`{p.papel}` | {tela} |")
    return "\n".join(linhas) + "\n"


def tabela_diferencas(base: Definicao, variante: Definicao) -> str:
    linhas = ["| Elemento | Mudança |", "|---|---|"]
    for codigo, e in variante.estados.items():
        if codigo not in base.estados:
            linhas.append(f"| estado `{codigo}` | acrescentado: {_celula(e.rotulo)} |")
        elif base.estados[codigo] != e:
            linhas.append(f"| estado `{codigo}` | alterado |")
    for codigo in base.estados:
        if codigo not in variante.estados:
            linhas.append(f"| estado `{codigo}` | removido |")
    for codigo, t in variante.transicoes.items():
        rota = f"{_rotulos(variante, t.origens)} → {variante.estados[t.destino].rotulo}"
        if codigo not in base.transicoes:
            linhas.append(f"| transição `{codigo}` | acrescentada: {_celula(rota)} ({_quem(t)}) |")
            continue
        antes = base.transicoes[codigo]
        mudancas = []
        if antes.destino != t.destino:
            mudancas.append(f"destino passa a {variante.estados[t.destino].rotulo}")
        if set(antes.origens) != set(t.origens):
            novas = [variante.estados[o].rotulo for o in t.origens if o not in antes.origens]
            sem = [base.estados[o].rotulo for o in antes.origens if o not in t.origens]
            if novas:
                mudancas.append("passa a partir também de " + ", ".join(novas))
            if sem:
                mudancas.append("deixa de partir de " + ", ".join(sem))
        if antes.guardas != t.guardas:
            mudancas.append("guardas alteradas")
        if antes.efeitos != t.efeitos:
            mudancas.append("efeitos alterados")
        if antes.papel != t.papel:
            mudancas.append(f"papel passa a `{t.papel}`")
        if not mudancas and antes != t:
            mudancas.append("alterada")
        if mudancas:
            linhas.append(f"| transição `{codigo}` | {_celula('; '.join(mudancas))} |")
    for codigo in base.transicoes:
        if codigo not in variante.transicoes:
            linhas.append(f"| transição `{codigo}` | removida |")
    for codigo, p in variante.paineis.items():
        if codigo not in base.paineis:
            linhas.append(f"| painel `{codigo}` | acrescentado: {_celula(p.titulo)} |")
        elif base.paineis[codigo] != p:
            linhas.append(f"| painel `{codigo}` | alterado |")
    for codigo, p in variante.papeis.items():
        if codigo not in base.papeis:
            linhas.append(f"| papel `{codigo}` | acrescentado |")
        elif base.papeis[codigo] != p:
            linhas.append(f"| papel `{codigo}` | mapeamento alterado |")
    return "\n".join(linhas) + "\n"


def referencia(acervo: Acervo, nome: str) -> str:
    defn = _definicao(acervo, nome)
    modelos = ", ".join(f"`{m.strip()}`" for m in defn.modelo.split(","))
    partes = [
        f"Arquivo `{acervo.arquivos[nome]}` · versão {defn.versao} · modelo(s) {modelos}\n",
        bloco_diagrama(defn),
        "**Estados**\n",
        tabela_estados(defn),
        "**Transições**\n",
        tabela_transicoes(defn),
        "**Papéis**\n",
        tabela_papeis(defn),
    ]
    paineis = tabela_paineis(defn)
    if paineis:
        partes += ["**Painéis**\n", paineis]
    for instalacao, defs in acervo.instalacoes.items():
        if nome in defs:
            variante = defs[nome]
            partes += [
                (f"**Instalação `{instalacao}`** (versão {variante.versao}, "
                 f"`workflows/instalacoes/{instalacao}/`)\n"),
                tabela_diferencas(defn, variante),
                bloco_diagrama(variante),
            ]
    return "\n".join(partes)


def indice(acervo: Acervo) -> str:
    linhas = ["| Workflow | Modelo(s) | Arquivo | Estados | Transições | Overlays |", "|---|---|---|---|---|---|"]
    for nome, defn in acervo.base.items():
        overlays = ", ".join(f"`{i}`" for i, defs in acervo.instalacoes.items() if nome in defs) or "—"
        modelos = ", ".join(f"`{m.strip()}`" for m in defn.modelo.split(","))
        linhas.append(f"| [`{nome}`](#{nome}) | {modelos} | `{acervo.arquivos[nome]}` | "
                      f"{len(defn.estados)} | {len(defn.transicoes)} | {overlays} |")
    return "\n".join(linhas) + "\n"


def _de_teste(modulo: str) -> bool:
    """Blocos registrados por suítes de teste não entram no catálogo documentado."""
    return modulo.startswith("tests.") or ".tests." in modulo or modulo.endswith(".tests")


def catalogo(acervo: Acervo) -> str:
    from .registro import CATALOGO

    usos: dict[tuple[str, str], list[str]] = {}

    def anotar(tipo, refs, onde):
        for r in refs:
            usos.setdefault((tipo, r.nome), []).append(onde)
            anotar("condicao", r.exceto_se, onde)

    todas = list(acervo.base.values()) + [d for defs in acervo.instalacoes.values() for d in defs.values()]
    for defn in todas:
        for t in defn.transicoes.values():
            onde = f"{defn.nome}.{t.codigo}"
            anotar("condicao", t.quando, onde)
            anotar("guarda", t.guardas, onde)
            anotar("efeito", t.efeitos, onde)

    partes = []
    for tipo, titulo, colecao in (("guarda", "Guardas", CATALOGO.guardas),
                                  ("condicao", "Condições", CATALOGO.condicoes),
                                  ("efeito", "Efeitos", CATALOGO.efeitos)):
        linhas = [f"**{titulo}**\n", "| Nome | O que faz | Módulo | Usado em |", "|---|---|---|---|"]
        for nome, bloco in sorted(colecao.items()):
            if _de_teste(bloco.funcao.__module__):
                continue
            onde = ", ".join(f"`{x}`" for x in sorted(set(usos.get((tipo, nome), [])))) or "—"
            linhas.append(f"| `{nome}` | {_celula(bloco.descricao)} | `{bloco.funcao.__module__}` | {onde} |")
        partes.append("\n".join(linhas) + "\n")
    return "\n".join(partes)


# ---------------------------------------------------------------------------
# Reescrita dos trechos marcados
# ---------------------------------------------------------------------------

def gerar(acervo: Acervo, tipo: str, alvo: str | None) -> str:
    if tipo == "diagrama":
        return bloco_diagrama(_definicao(acervo, alvo or ""))
    if tipo == "referencia":
        return referencia(acervo, alvo or "")
    if tipo == "indice":
        return indice(acervo)
    if tipo == "catalogo":
        return catalogo(acervo)
    raise DefinicaoInvalida(tipo, [f"tipo de trecho desconhecido '{tipo}'"])


def atualizar_texto(texto: str, acervo: Acervo) -> str:
    def trocar(m: re.Match) -> str:
        return f"{m.group(1)}{gerar(acervo, m.group('tipo'), m.group('alvo'))}{m.group(5)}"
    return MARCADOR.sub(trocar, texto)


def arquivos_com_trechos(raiz_docs: Path) -> list[Path]:
    return sorted(p for p in raiz_docs.rglob("*.md") if "<!-- workflow-doc:" in p.read_text(encoding="utf-8"))


def workflows_com_referencia(raiz_docs: Path) -> set[str]:
    nomes = set()
    for caminho in arquivos_com_trechos(raiz_docs):
        for m in MARCADOR.finditer(caminho.read_text(encoding="utf-8")):
            if m.group("tipo") == "referencia":
                nomes.add(m.group("alvo"))
    return nomes


def atualizar(raiz_docs: Path, *, escrever: bool = True) -> list[Path]:
    """Regenera os trechos marcados. Devolve os arquivos que mudaram (ou mudariam, sem ``escrever``)."""
    acervo = carregar_acervo()
    alterados = []
    for caminho in arquivos_com_trechos(raiz_docs):
        atual = caminho.read_text(encoding="utf-8")
        novo = atualizar_texto(atual, acervo)
        if novo != atual:
            alterados.append(caminho)
            if escrever:
                caminho.write_text(novo, encoding="utf-8")
    return alterados
