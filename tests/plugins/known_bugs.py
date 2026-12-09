"""Plugin pytest para rastreamento de defeitos conhecidos (bug register).

Uso no teste::

    @pytest.mark.known_bug("BUG-007")
    def test_algo():
        ...

Comportamento:

* O ID precisa existir em ``tests/known_bugs.py`` (registro único de defeitos);
  IDs desconhecidos abortam a coleta — o registro nunca fica dessincronizado.
* O teste vira ``xfail(strict=True)``: enquanto o defeito existir, a suíte
  continua verde; quando o defeito for corrigido o teste passa (XPASS) e a
  suíte FALHA, obrigando a remover o marcador e fechar o bug no registro.
* ``--run-known-bugs`` desliga o xfail para ver as falhas reais (traceback).
* ``--known-bugs-report=CAMINHO`` gera o registro em Markdown com o status
  observado na execução (reproduzindo / corrigido / não executado).
"""

from __future__ import annotations

import datetime as _dt
import os
from collections import defaultdict

import pytest

from tests.known_bugs import BUGS, SEVERIDADES

_RESULTADOS: dict[str, list[tuple[str, str]]] = defaultdict(list)


def pytest_addoption(parser):
    group = parser.getgroup("known-bugs")
    group.addoption(
        "--run-known-bugs",
        action="store_true",
        default=False,
        help="Executa testes marcados com known_bug sem xfail (mostra a falha real).",
    )
    group.addoption(
        "--known-bugs-report",
        action="store",
        default=None,
        metavar="PATH",
        help="Gera relatório Markdown do registro de bugs com o status observado.",
    )


def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "known_bug(bug_id): teste reproduz um defeito catalogado em tests/known_bugs.py",
    )


def pytest_collection_modifyitems(config, items):
    run_raw = config.getoption("--run-known-bugs")
    desconhecidos = []
    for item in items:
        for marker in item.iter_markers("known_bug"):
            bug_id = marker.args[0] if marker.args else None
            if bug_id not in BUGS:
                desconhecidos.append(f"{item.nodeid} -> {bug_id!r}")
                continue
            if not run_raw:
                item.add_marker(
                    pytest.mark.xfail(strict=True, reason=f"{bug_id}: {BUGS[bug_id]['titulo']}")
                )
    if desconhecidos:
        raise pytest.UsageError(
            "known_bug com ID não registrado em tests/known_bugs.py:\n  " + "\n  ".join(desconhecidos)
        )


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    if report.when != "call" and not (report.when == "setup" and report.outcome != "passed"):
        return
    for marker in item.iter_markers("known_bug"):
        bug_id = marker.args[0]
        if hasattr(report, "wasxfail"):
            estado = "reproduz" if report.skipped else "corrigido?"
        elif report.failed:
            # strict XPASS também cai aqui (falha); ou modo --run-known-bugs
            estado = "corrigido?" if "XPASS" in str(report.longrepr) else "reproduz"
        else:
            estado = "corrigido?"
        _RESULTADOS[bug_id].append((item.nodeid, estado))


def pytest_terminal_summary(terminalreporter, exitstatus, config):
    tr = terminalreporter
    if _RESULTADOS:
        tr.section("Registro de defeitos conhecidos (tests/known_bugs.py)")
    for bug_id in sorted(_RESULTADOS):
        estados = {estado for _, estado in _RESULTADOS[bug_id]}
        resumo = "REPRODUZ" if estados == {"reproduz"} else "POSSIVELMENTE CORRIGIDO"
        tr.write_line(f"{bug_id} [{BUGS[bug_id]['severidade']}] {resumo}: {BUGS[bug_id]['titulo']}")

    # O relatório é gerado mesmo com o registro vazio (senão o Markdown antigo continuaria publicado).
    caminho = config.getoption("--known-bugs-report")
    if caminho:
        os.makedirs(os.path.dirname(os.path.abspath(caminho)), exist_ok=True)
        with open(caminho, "w", encoding="utf-8") as fh:
            fh.write(_render_markdown())
        tr.write_line(f"Relatório gerado em {caminho}")


def _status_bug(bug_id: str) -> str:
    resultados = _RESULTADOS.get(bug_id)
    if not resultados:
        return "não executado"
    estados = {estado for _, estado in resultados}
    if estados == {"reproduz"}:
        return "🔴 reproduz"
    if "reproduz" in estados:
        return "🟠 parcial"
    return "🟢 corrigido? (remover marcador)"


def _render_markdown() -> str:
    linhas = [
        "# Registro de Defeitos Conhecidos",
        "",
        "!!! info \"Arquivo gerado\"",
        "    Gerado por `pytest --known-bugs-report=docs/qualidade/bugs_conhecidos.md`.",
        "    A fonte da verdade é `tests/known_bugs.py`; não edite este arquivo à mão.",
        "",
        f"Última geração: {_dt.datetime.now(tz=_dt.UTC).date().isoformat()} · Total de defeitos: {len(BUGS)}",
        "",
        "## Resumo por severidade",
        "",
        "| Severidade | Significado | Qtd. |",
        "|---|---|---|",
    ]
    for sev, desc in SEVERIDADES.items():
        qtd = sum(1 for b in BUGS.values() if b["severidade"] == sev)
        linhas.append(f"| {sev} | {desc} | {qtd} |")

    linhas += [
        "",
        "## Índice",
        "",
        "| ID | Sev. | Área | Título | Status na última execução |",
        "|---|---|---|---|---|",
    ]
    for bug_id, bug in BUGS.items():
        linhas.append(
            f"| [{bug_id}](#{bug_id.lower()}) | {bug['severidade']} | {bug['area']} | "
            f"{bug['titulo']} | {_status_bug(bug_id)} |"
        )

    linhas += ["", "## Detalhamento", ""]
    for bug_id, bug in BUGS.items():
        linhas += [
            f"### {bug_id}",
            "",
            f"**{bug['titulo']}**",
            "",
            f"- **Severidade:** {bug['severidade']}",
            f"- **Área:** {bug['area']}",
            f"- **Comportamento documentado:** {bug['esperado']}",
            f"- **Comportamento observado:** {bug['observado']}",
            f"- **Referência na documentação:** {bug['doc']}",
            f"- **Local provável no código:** {bug['local']}",
        ]
        if bug.get("sugestao"):
            linhas.append(f"- **Sugestão de correção:** {bug['sugestao']}")
        testes = sorted({nodeid for nodeid, _ in _RESULTADOS.get(bug_id, [])})
        if testes:
            linhas.append("- **Testes que reproduzem:**")
            linhas += [f"    - `{t}`" for t in testes]
        linhas.append("")
    return "\n".join(linhas) + "\n"
