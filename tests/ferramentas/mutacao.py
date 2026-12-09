"""Teste de mutação amostral dos módulos de controle (docs/qualidade/avaliacao_estrutura_testes.md §5).

Para cada alvo, enumera por AST os pontos de mutação dentro de funções (comparações, ``and``/``or``,
``not``, operadores aritméticos, constantes booleanas e inteiras, condição de ``if``), sorteia uma
amostra fixa e roda os testes do módulo contra cada mutante numa cópia do repositório. Mutante
"morto" = algum teste falhou. Sobrevivente em linha coberta = comportamento sem asserção.

Uso::

    python tests/ferramentas/mutacao.py                 # todos os alvos, amostra padrão
    python tests/ferramentas/mutacao.py --alvo motor -n 20
    python tests/ferramentas/mutacao.py --relatorio mutacao.md --minimo 80

Sai com código 1 quando ``--minimo`` é informado e algum alvo fica abaixo dele.
"""

from __future__ import annotations

import argparse
import ast
import random
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]

ALVOS = {
    "motor": (
        "commons/workflow/engine.py",
        ["commons/workflow/tests", "tests/workflow_alternativo"],
    ),
    "retencoes": (
        "apps/retencoes/services/impostos.py",
        [
            "apps/retencoes/tests",
            "apps/pagamentos/tests/fiscal",
            "tests/fluxos/test_retencoes.py",
            "tests/fluxos/test_notas_fiscais_retencoes.py",
            "tests/fluxos/test_recolhimento_guia.py",
            "tests/fluxos/test_reinf.py",
        ],
    ),
    "valores_receber": (
        "apps/valores_receber/services.py",
        ["tests/fluxos/test_valores_a_receber.py"],
    ),
    "vinculos_diaria": (
        "apps/verbas_indenizatorias/services/vinculos_diaria.py",
        [
            "apps/verbas_indenizatorias/tests",
            "tests/fluxos/test_diarias.py",
            "tests/fluxos/test_reembolso_combustivel.py",
            "tests/fluxos/test_tramitacao_diaria.py",
        ],
    ),
    "conselho_colegiado": (
        "apps/pagamentos/views/post_payment/conselho/colegiado.py",
        [
            "tests/fluxos/test_conselho_fiscal_colegiado.py",
            "tests/fluxos/test_conselho_risco_dossie.py",
        ],
    ),
}

TROCA_CMP = {
    ast.Eq: ast.NotEq,
    ast.NotEq: ast.Eq,
    ast.Lt: ast.LtE,
    ast.LtE: ast.Lt,
    ast.Gt: ast.GtE,
    ast.GtE: ast.Gt,
    ast.In: ast.NotIn,
    ast.NotIn: ast.In,
    ast.Is: ast.IsNot,
    ast.IsNot: ast.Is,
}
TROCA_BIN = {ast.Add: ast.Sub, ast.Sub: ast.Add, ast.Mult: ast.Div, ast.Div: ast.Mult}


def pontos(arvore) -> list[tuple[str, ast.AST, int | None]]:
    dentro = set()
    for f in ast.walk(arvore):
        if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)):
            dentro.update(id(x) for x in ast.walk(f))
    saida = []
    for n in ast.walk(arvore):
        if id(n) not in dentro:
            continue
        if isinstance(n, ast.Compare):
            saida += [
                ("cmp", n, i) for i, op in enumerate(n.ops) if type(op) in TROCA_CMP
            ]
        elif isinstance(n, ast.BoolOp):
            saida.append(("bool", n, None))
        elif isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.Not):
            saida.append(("not", n, None))
        elif isinstance(n, ast.BinOp) and type(n.op) in TROCA_BIN:
            saida.append(("bin", n, None))
        elif isinstance(n, ast.Constant) and isinstance(n.value, bool):
            saida.append(("boolconst", n, None))
        elif isinstance(n, ast.Constant) and type(n.value) is int:
            saida.append(("num", n, None))
        elif isinstance(n, ast.If):
            saida.append(("ifneg", n, None))
    return saida


class _RemoverNot(ast.NodeTransformer):
    def __init__(self, alvo):
        self.alvo = alvo

    def visit_UnaryOp(self, node):
        self.generic_visit(node)
        return node.operand if node is self.alvo else node


def aplicar(fonte: str, indice: int) -> tuple[str, str, int]:
    arvore = ast.parse(fonte)
    tipo, no, i = pontos(arvore)[indice]
    linha = no.lineno
    if tipo == "cmp":
        no.ops[i] = TROCA_CMP[type(no.ops[i])]()
    elif tipo == "bool":
        no.op = ast.Or() if isinstance(no.op, ast.And) else ast.And()
    elif tipo == "not":
        arvore = _RemoverNot(no).visit(arvore)
    elif tipo == "bin":
        no.op = TROCA_BIN[type(no.op)]()
    elif tipo == "boolconst":
        no.value = not no.value
    elif tipo == "num":
        no.value += 1
    elif tipo == "ifneg":
        no.test = ast.UnaryOp(op=ast.Not(), operand=no.test)
    ast.fix_missing_locations(arvore)
    return ast.unparse(arvore), tipo, linha


def _pytest(copia: Path, testes: list[str]) -> int:
    comando = [
        sys.executable,
        "-m",
        "pytest",
        "-q",
        "-x",
        "-p",
        "no:cacheprovider",
        "-p",
        "no:randomly",
        "--nomigrations",
        "-o",
        "addopts=-p tests.plugins.known_bugs",
        *testes,
    ]
    try:
        return subprocess.run(
            comando, cwd=copia, capture_output=True, timeout=600, check=False
        ).returncode
    except subprocess.TimeoutExpired:
        return -1  # laço infinito provocado pelo mutante: conta como morto


def rodar(nome: str, amostra: int, semente: int) -> dict:
    arquivo, testes = ALVOS[nome]
    with tempfile.TemporaryDirectory(prefix=f"mutacao_{nome}_") as tmp:
        copia = Path(tmp) / "repo"
        shutil.copytree(
            RAIZ,
            copia,
            ignore=shutil.ignore_patterns(
                ".git", "node_modules", "__pycache__", "media"
            ),
        )
        alvo = copia / arquivo
        original = alvo.read_text(encoding="utf-8")
        total = len(pontos(ast.parse(original)))
        random.seed(semente)
        indices = sorted(random.sample(range(total), min(amostra, total)))
        alvo.write_text(ast.unparse(ast.parse(original)), encoding="utf-8")
        if _pytest(copia, testes) != 0:
            raise SystemExit(
                f"{nome}: os testes falham sem mutação; corrija a suíte antes de medir."
            )
        sobreviventes = []
        for indice in indices:
            mutado, tipo, linha = aplicar(original, indice)
            alvo.write_text(mutado, encoding="utf-8")
            if _pytest(copia, testes) == 0:
                sobreviventes.append((linha, tipo))
        alvo.write_text(original, encoding="utf-8")
    mortos = len(indices) - len(sobreviventes)
    return {
        "nome": nome,
        "arquivo": arquivo,
        "pontos": total,
        "testados": len(indices),
        "mortos": mortos,
        "escore": 100.0 * mortos / max(len(indices), 1),
        "sobreviventes": sorted(sobreviventes),
    }


def relatorio(resultados: list[dict]) -> str:
    linhas = [
        "# Teste de mutação (amostra)",
        "",
        "| Alvo | Arquivo | Mutantes | Mortos | Escore |",
        "|---|---|---:|---:|---:|",
    ]
    for r in resultados:
        linhas.append(
            f"| {r['nome']} | `{r['arquivo']}` | {r['testados']} de {r['pontos']} | {r['mortos']} | "
            f"{r['escore']:.1f}% |"
        )
    for r in resultados:
        if r["sobreviventes"]:
            linhas += ["", f"## Sobreviventes — {r['nome']}", ""]
            linhas += [
                f"- `{r['arquivo']}:{linha}` ({tipo})"
                for linha, tipo in r["sobreviventes"]
            ]
    return "\n".join(linhas) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--alvo",
        action="append",
        choices=sorted(ALVOS),
        help="alvo (repetível); padrão: todos",
    )
    parser.add_argument(
        "-n", "--amostra", type=int, default=50, help="mutantes por alvo (padrão 50)"
    )
    parser.add_argument("--semente", type=int, default=42)
    parser.add_argument("--relatorio", help="grava o relatório Markdown neste caminho")
    parser.add_argument(
        "--minimo",
        type=float,
        help="escore mínimo por alvo; abaixo disso sai com código 1",
    )
    args = parser.parse_args()

    resultados = []
    for nome in args.alvo or sorted(ALVOS):
        r = rodar(nome, args.amostra, args.semente)
        print(
            f"{nome}: {r['mortos']}/{r['testados']} mortos ({r['escore']:.1f}%)",
            flush=True,
        )
        resultados.append(r)
    texto = relatorio(resultados)
    if args.relatorio:
        Path(args.relatorio).write_text(texto, encoding="utf-8")
    print(texto)
    if args.minimo is not None and any(r["escore"] < args.minimo for r in resultados):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
