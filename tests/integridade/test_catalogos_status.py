"""Consultas aos catálogos de status renomeados usam o campo atual.

``StatusChoicesProcesso``/``StatusChoicesPendencias`` são aliases de ``StatusOpcoesProcesso``/
``StatusOpcoesPendencia``, cujo campo é ``opcao_status``. Uma consulta com o nome antigo
(``status_choice``) só falha em tempo de execução (FieldError → HTTP 500), como no BUG-004 e no
BUG-048. Os demais catálogos (retenções, suprimentos, verbas) continuam com ``status_choice``.
"""

import ast

import pytest

from tests.integridade.rotas import RAIZ, _arquivos_fonte

pytestmark = pytest.mark.integridade

CATALOGOS_RENOMEADOS = {
    "StatusChoicesProcesso", "StatusOpcoesProcesso", "StatusChoicesPendencias", "StatusOpcoesPendencia",
}


def _modelo_da_consulta(call: ast.Call) -> str | None:
    """Para ``Modelo.objects.<metodo>(...)`` devolve ``Modelo``."""
    func = call.func
    if not (isinstance(func, ast.Attribute) and isinstance(func.value, ast.Attribute)):
        return None
    if func.value.attr != "objects" or not isinstance(func.value.value, ast.Name):
        return None
    return func.value.value.id


def _usa_campo_antigo(call: ast.Call) -> bool:
    for kw in call.keywords:
        if kw.arg and kw.arg.split("__")[0] == "status_choice":
            return True
        if kw.arg == "defaults" and isinstance(kw.value, ast.Dict):
            if any(isinstance(k, ast.Constant) and k.value == "status_choice" for k in kw.value.keys):
                return True
    return False


def _ocorrencias():
    for arq in _arquivos_fonte(".py"):
        if "migrations" in arq.parts or "tests" in arq.parts:
            continue
        arvore = ast.parse(arq.read_text(errors="ignore"))
        for no in ast.walk(arvore):
            if isinstance(no, ast.Call) and _modelo_da_consulta(no) in CATALOGOS_RENOMEADOS and _usa_campo_antigo(no):
                yield f"{arq.relative_to(RAIZ)}:{no.lineno}"


def test_catalogos_renomeados_nao_usam_status_choice():
    ocorrencias = sorted(_ocorrencias())
    assert not ocorrencias, "Consulta com 'status_choice' em catálogo cujo campo é 'opcao_status': " + ", ".join(ocorrencias)
