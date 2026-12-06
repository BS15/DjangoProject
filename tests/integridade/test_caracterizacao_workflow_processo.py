"""Caracterização do comportamento atual do fluxo de ``Processo`` (Fase 0 do plano de workflow).

Registra, em snapshots versionados, o comportamento de hoje para servir de régua na migração para o
motor de workflow (``docs/arquitetura/plano_reestruturacao_workflow.md``, Fase 2):

1. **Camada de modelo** (``verificar_turnpike``): para cada par (origem, destino) dos 12 status,
   quais mensagens de bloqueio o turnpike produz em três cenários de lastro documental.
2. **Camada de ação** (views/serviços): o grafo de transições efetivamente disponível, extraído
   do código-fonte: qual função move de qual status para qual, sob qual permissão.

Os snapshots ficam em ``tests/integridade/snapshots/``. Divergência = mudança de comportamento.
Para regravar intencionalmente: ``ATUALIZAR_SNAPSHOTS=1 python -m pytest <este arquivo>`` e revisar
o diff no PR.
"""

from __future__ import annotations

import ast
import json
import os
import re
from pathlib import Path

import pytest

from apps.pagamentos.domain_models import ProcessoStatus
from apps.pagamentos.validators import verificar_turnpike

pytestmark = pytest.mark.integridade

RAIZ = Path(__file__).resolve().parents[2]
SNAPSHOTS = Path(__file__).parent / "snapshots"
ATUALIZAR = os.environ.get("ATUALIZAR_SNAPSHOTS") == "1"

STATUS = [s.value for s in ProcessoStatus]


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


# ---------------------------------------------------------------------------
# 1. Camada de modelo: verificar_turnpike
# ---------------------------------------------------------------------------

def _processo_no_cenario(builder, origem: str, cenario: str):
    if cenario == "sem_lastro":
        return builder.criar(origem)
    if cenario == "lastro_da_etapa":
        return builder.em_status(origem)
    # lastro_completo: tudo que qualquer turnpike pode exigir
    processo = builder.criar(origem)
    builder.documento_orcamentario(processo)
    builder.nota_fiscal(processo)
    builder.comprovante(processo)
    return processo


@pytest.mark.django_db
def test_matriz_turnpike_processo(builder):
    matriz: dict[str, dict[str, dict[str, list[str]]]] = {}
    for cenario in ("sem_lastro", "lastro_da_etapa", "lastro_completo"):
        matriz[cenario] = {}
        for origem in STATUS:
            processo = _processo_no_cenario(builder, origem, cenario)
            linha = {}
            for destino in STATUS:
                if destino == origem:
                    continue
                erros = verificar_turnpike(processo, origem, destino)
                if erros:  # só registra pares com bloqueio; ausente = liberado no modelo
                    linha[destino] = sorted(_normalizar(e) for e in erros)
            matriz[cenario][origem] = linha
    _comparar_ou_gravar("turnpike_processo.json", matriz)


# ---------------------------------------------------------------------------
# 2. Camada de ação: grafo de transições extraído do código-fonte
# ---------------------------------------------------------------------------

_CHAVES_ORIGEM = {"status_origem", "status_origem_esperado"}
_CHAVES_DESTINO = {"status_destino", "new_status", "status_devolucao", "approve_status"}


def _valor_status(no: ast.AST) -> str | None:
    """``ProcessoStatus.X`` / ``StatusProcesso.X`` -> valor do enum."""
    if isinstance(no, ast.Attribute) and isinstance(no.value, ast.Name) and no.value.id in {"ProcessoStatus", "StatusProcesso"}:
        return ProcessoStatus[no.attr].value
    return None


def _permissoes(func: ast.FunctionDef) -> list[str]:
    perms = []
    for dec in func.decorator_list:
        if isinstance(dec, ast.Call) and getattr(dec.func, "id", None) == "permission_required":
            perms += [a.value for a in dec.args if isinstance(a, ast.Constant)]
    return perms


def _transicoes_do_arquivo(caminho: Path) -> list[dict]:
    arvore = ast.parse(caminho.read_text(encoding="utf-8"))
    achados = []
    for func in ast.walk(arvore):
        if not isinstance(func, ast.FunctionDef):
            continue
        origens, destinos = set(), set()
        for no in ast.walk(func):
            if not isinstance(no, ast.Call):
                continue
            for kw in no.keywords:
                valor = _valor_status(kw.value)
                if valor and kw.arg in _CHAVES_ORIGEM:
                    origens.add(valor)
                elif valor and kw.arg in _CHAVES_DESTINO:
                    destinos.add(valor)
            nome = getattr(no.func, "attr", None) or getattr(no.func, "id", None)
            if nome in {"avancar_status", "_atribuir_status_manual"} and no.args:
                valor = _valor_status(no.args[0])
                if valor:
                    destinos.add(valor)
        if destinos:
            achados.append({
                "funcao": f"{caminho.relative_to(RAIZ).as_posix()}::{func.name}",
                "origens": sorted(origens),
                "destinos": sorted(destinos),
                "permissoes": _permissoes(func),
            })
    return achados


def test_grafo_transicoes_processo_por_acao():
    raizes = [RAIZ / "apps" / "pagamentos" / "views", RAIZ / "apps" / "pagamentos" / "services",
              RAIZ / "apps" / "pagamentos" / "domain_models"]
    grafo = []
    for raiz in raizes:
        for caminho in sorted(raiz.rglob("*.py")):
            if "tests" in caminho.parts:
                continue
            grafo += _transicoes_do_arquivo(caminho)
    _comparar_ou_gravar("transicoes_processo_acoes.json", {"transicoes": grafo})
