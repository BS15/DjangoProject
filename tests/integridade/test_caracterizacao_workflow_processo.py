"""Caracterização do fluxo de ``Processo`` sobre o motor de workflow (Fase 2 do plano).

A Fase 0 gravou em ``snapshots/turnpike_processo.json`` o que o antigo ``verificar_turnpike``
bloqueava em cada par (origem, destino). Esse snapshot fica congelado como régua: o primeiro teste
prova que as guardas do YAML reproduzem cada bloqueio antigo na transição correspondente.

Os demais registram o comportamento atual, em snapshots versionados:

1. **Guardas** (``snapshots/guardas_processo.json``): para cada transição e cada estado de origem,
   as mensagens que ``Workflow.verificar`` produz em três cenários de lastro documental.
2. **Ações** (``snapshots/transicoes_processo_acoes.json``): que função de view/serviço aciona que
   transição, sob qual permissão, extraído do código-fonte.

Divergência = mudança de comportamento. Para regravar intencionalmente:
``ATUALIZAR_SNAPSHOTS=1 python -m pytest <este arquivo>`` e revisar o diff no PR.
"""

from __future__ import annotations

import ast
import json
import os
import re
from pathlib import Path

import pytest

from apps.pagamentos.domain_models import EstadoProcesso, Processo
from commons.workflow.api import get_workflow

pytestmark = pytest.mark.integridade

RAIZ = Path(__file__).resolve().parents[2]
SNAPSHOTS = Path(__file__).parent / "snapshots"
ATUALIZAR = os.environ.get("ATUALIZAR_SNAPSHOTS") == "1"

CENARIOS = ("sem_lastro", "lastro_da_etapa", "lastro_completo")

# Transições cujo caminho antigo gravava o status direto, sem passar pelo turnpike: não herdam
# os bloqueios dele. (A única, encerrar_prestacao_suprimento, saiu do workflow em 2026-12: o
# suprimento é pago pela esteira normal antes da prestação de contas.)
SEM_TURNPIKE_ANTIGO: set[str] = set()


def _normalizar(msg: str) -> str:
    """Remove partes voláteis (ids, números de NF gerados) para o snapshot ser estável."""
    msg = re.sub(r"NF-[0-9a-f]{5}", "NF-<x>", msg)
    msg = re.sub(r"#\d+", "#<id>", msg)
    msg = re.sub(r"\(id \d+\)", "(id <id>)", msg)
    return msg


def _comparar_ou_gravar(nome: str, atual: dict) -> None:
    caminho = SNAPSHOTS / nome
    if ATUALIZAR or not caminho.exists():
        SNAPSHOTS.mkdir(exist_ok=True)
        caminho.write_text(json.dumps(atual, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        if not ATUALIZAR:
            pytest.skip(f"Snapshot {nome} criado; rode novamente para comparar.")
        return
    esperado = json.loads(caminho.read_text(encoding="utf-8"))
    assert atual == esperado, (
        f"Comportamento divergiu do snapshot {nome}. Se a mudança for intencional, regrave com "
        "ATUALIZAR_SNAPSHOTS=1 e justifique no PR."
    )


def _processo_no_cenario(builder, origem: str, cenario: str):
    if cenario == "sem_lastro":
        return builder.criar(origem)
    if cenario == "lastro_da_etapa":
        return builder.em_status(origem)
    # lastro_completo: tudo que qualquer guarda pode exigir
    processo = builder.criar(origem)
    builder.documento_orcamentario(processo)
    builder.nota_fiscal(processo)
    builder.comprovante(processo)
    return processo


def _matriz_guardas(builder) -> dict[str, dict[str, dict[str, list[str]]]]:
    """``{cenario: {origem: {transicao: [mensagens]}}}``; só registra transições bloqueadas."""
    wf = get_workflow(Processo)
    matriz = {}
    for cenario in CENARIOS:
        matriz[cenario] = {}
        for origem in EstadoProcesso.values:
            transicoes = wf.definicao.transicoes_de(origem)
            if not transicoes:
                continue
            processo = _processo_no_cenario(builder, origem, cenario)
            linha = {}
            for t in transicoes:
                erros = wf.verificar(processo, t.codigo)
                if erros:
                    linha[t.codigo] = sorted(_normalizar(e) for e in erros)
            matriz[cenario][origem] = linha
    return matriz


# ---------------------------------------------------------------------------
# Régua da Fase 0: as guardas reproduzem o antigo turnpike
# ---------------------------------------------------------------------------

@pytest.mark.django_db
def test_guardas_reproduzem_os_bloqueios_do_turnpike_antigo(builder):
    """Cada bloqueio gravado na Fase 0 aparece na transição de mesma origem e destino.

    O turnpike antigo bloqueava pares (origem, destino) sem dono; no motor, o par vira uma
    transição nomeada. Pares sem transição não são mais alcançáveis e saem da comparação.
    """
    defn = get_workflow(Processo).definicao
    por_rotulo = {e.rotulo: c for c, e in defn.estados.items()}
    antigo = json.loads((SNAPSHOTS / "turnpike_processo.json").read_text(encoding="utf-8"))
    atual = _matriz_guardas(builder)

    faltando = []
    comparados = 0
    for cenario, linhas in antigo.items():
        for rotulo_origem, destinos in linhas.items():
            origem = por_rotulo[rotulo_origem]
            for rotulo_destino, mensagens in destinos.items():
                destino = por_rotulo[rotulo_destino]
                transicoes = [
                    t.codigo for t in defn.transicoes_de(origem)
                    if t.destino == destino and t.codigo not in SEM_TURNPIKE_ANTIGO
                ]
                if not transicoes:
                    continue
                comparados += 1
                for codigo in transicoes:
                    novas = set(atual[cenario].get(origem, {}).get(codigo, []))
                    ausentes = set(mensagens) - novas
                    if ausentes:
                        faltando.append(f"{cenario} {codigo} ({origem}): {sorted(ausentes)}")
    assert comparados, "nenhum par do snapshot antigo corresponde a uma transição"
    assert not faltando, "Bloqueios do turnpike que as guardas não reproduzem:\n" + "\n".join(faltando)


# ---------------------------------------------------------------------------
# 1. Guardas do motor
# ---------------------------------------------------------------------------

@pytest.mark.django_db
def test_matriz_guardas_processo(builder):
    _comparar_ou_gravar("guardas_processo.json", _matriz_guardas(builder))


# ---------------------------------------------------------------------------
# 2. Camada de ação: que código aciona que transição
# ---------------------------------------------------------------------------

def _permissoes(func: ast.FunctionDef) -> list[str]:
    perms = []
    for dec in func.decorator_list:
        nome = getattr(dec.func, "id", None) if isinstance(dec, ast.Call) else None
        if nome == "permission_required":
            perms += [a.value for a in dec.args if isinstance(a, ast.Constant)]
        elif nome in ("tela_de_painel", "acao_de_fluxo") and len(dec.args) >= 2:
            # apps/pagamentos/views/acesso_fluxo.py: (rota|ação, permissão Django legada)
            perms += [a.value for a in dec.args[1:2] if isinstance(a, ast.Constant)]
    return perms


def _texto(no: ast.AST) -> str | None:
    return no.value if isinstance(no, ast.Constant) and isinstance(no.value, str) else None


def _transicoes_do_arquivo(caminho: Path) -> list[dict]:
    """Funções que nomeiam transições: ``transicionar("x")``, ``executar(obj, "x", ...)`` ou ``transicao="x"``."""
    arvore = ast.parse(caminho.read_text(encoding="utf-8"))
    achados = []
    for func in ast.walk(arvore):
        if not isinstance(func, ast.FunctionDef):
            continue
        nomes = set()
        # parâmetro ``transicao="x"`` com valor padrão também nomeia a transição
        args = func.args.args[len(func.args.args) - len(func.args.defaults):] + func.args.kwonlyargs
        padroes = list(func.args.defaults) + list(func.args.kw_defaults)
        for arg, padrao in zip(args, padroes, strict=True):
            if arg.arg == "transicao" and padrao is not None and _texto(padrao):
                nomes.add(_texto(padrao))
        for no in ast.walk(func):
            if not isinstance(no, ast.Call):
                continue
            for kw in no.keywords:
                if kw.arg == "transicao" and _texto(kw.value):
                    nomes.add(_texto(kw.value))
            metodo = getattr(no.func, "attr", None)
            if metodo == "transicionar" and no.args and _texto(no.args[0]):
                nomes.add(_texto(no.args[0]))
            if metodo == "executar" and len(no.args) >= 2 and _texto(no.args[1]):
                nomes.add(_texto(no.args[1]))
        if nomes:
            achados.append({
                "funcao": f"{caminho.relative_to(RAIZ).as_posix()}::{func.name}",
                "transicoes": sorted(nomes),
                "permissoes": _permissoes(func),
            })
    return achados


def _grafo_acoes() -> list[dict]:
    grafo = []
    for app in ("pagamentos", "suprimentos", "verbas_indenizatorias", "retencoes"):
        for caminho in sorted((RAIZ / "apps" / app).rglob("*.py")):
            if "tests" in caminho.parts or "migrations" in caminho.parts:
                continue
            grafo += _transicoes_do_arquivo(caminho)
    return grafo


def test_grafo_transicoes_processo_por_acao():
    _comparar_ou_gravar("transicoes_processo_acoes.json", {"transicoes": _grafo_acoes()})


def test_toda_transicao_nomeada_no_codigo_existe_e_toda_transicao_tem_acao():
    """O código só nomeia transições de algum workflow; toda transição do processo tem ação.

    As verbas indenizatórias (``workflows/verba_indenizatoria.yaml``) e a prestação de contas
    também são varridas aqui; a cobertura delas está em ``test_workflow_verbas.py``.
    """
    from commons.workflow.carregador import repositorio

    todas = {t for nome in repositorio().vigentes for t in get_workflow(nome).definicao.transicoes}
    definidas = set(get_workflow(Processo).definicao.transicoes)
    usadas = {nome for item in _grafo_acoes() for nome in item["transicoes"]}
    # Transições sem tela especializada são acionadas pela tela genérica (views/fluxo_generico.py).
    from apps.pagamentos import fluxo

    genericas = {
        c for c, t in get_workflow(Processo).definicao.transicoes.items()
        if t.acao not in fluxo.ACOES_USADAS and not t.automatica
    }
    assert usadas - todas == set(), f"código aciona transições inexistentes: {sorted(usadas - todas)}"
    sem_acao = definidas - usadas - genericas
    assert sem_acao == set(), f"transições sem ação que as acione: {sorted(sem_acao)}"
