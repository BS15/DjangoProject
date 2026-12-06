"""System check e comandos de gestão."""

import io

import pytest
import yaml
from django.core.management import CommandError, call_command

from commons.workflow.checks import verificar_definicoes
from commons.workflow.management.commands.workflow_diagrama import mermaid

from .conftest import definicao_bruta


def _dir_com(tmp_path, nome, dados):
    d = tmp_path / "wf"
    d.mkdir(exist_ok=True)
    (d / nome).write_text(yaml.safe_dump(dados, allow_unicode=True), encoding="utf-8")
    return d


def test_check_sem_definicoes_nao_acusa(settings, tmp_path):
    settings.WORKFLOW_DEFINICOES_DIRS = [tmp_path / "vazio"]
    assert verificar_definicoes() == []


def test_check_acusa_definicao_invalida(settings, tmp_path):
    settings.WORKFLOW_DEFINICOES_DIRS = [_dir_com(tmp_path, "ruim.yaml", definicao_bruta(transicoes={}))]
    erros = verificar_definicoes()
    assert [e.id for e in erros] == ["workflow.E001"]
    assert "não é final e não tem transição de saída" in erros[0].hint


def test_comando_validar(settings, tmp_path):
    settings.WORKFLOW_DEFINICOES_DIRS = [_dir_com(tmp_path, "ok.yaml", definicao_bruta())]
    saida = io.StringIO()
    call_command("workflow_validar", stdout=saida)
    assert "OK  pedido_teste@1 (vigente): 6 estados, 7 transições, 3 papéis, 1 guarda(s) obrigatória(s)" in saida.getvalue()


def test_comando_validar_falha_em_ci(settings, tmp_path):
    settings.WORKFLOW_DEFINICOES_DIRS = [_dir_com(tmp_path, "ruim.yaml", definicao_bruta(estados={}))]
    with pytest.raises(CommandError, match="1 definição"):
        call_command("workflow_validar", stdout=io.StringIO(), stderr=io.StringIO())


def test_diagrama_mermaid(repo):
    texto = mermaid(repo.obter("pedido_teste"))
    assert texto.startswith("stateDiagram-v2")
    assert "[*] --> rascunho" in texto
    assert "em_conferencia --> conferido : Conferir [conferente]" in texto
    assert "aprovado : Aprovado (marco: aprovado, selado)" in texto
    assert "arquivado --> [*]" in texto
