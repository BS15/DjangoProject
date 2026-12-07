"""Painéis (telas de trabalho) e cores de estado na definição."""

import copy

import pytest

from commons.workflow.definicao import aplicar_overlay, construir
from commons.workflow.excecoes import DefinicaoInvalida

from .conftest import definicao_bruta

PAINEIS = {
    "conferencia": {"titulo": "Conferência", "estados": ["em_conferencia"], "papel": "conferente",
                    "url": "x:conferencia", "icone": "bi-check", "secao": "controle"},
    "aprovacao": {"titulo": "Aprovação", "estados": ["conferido"], "papel": "aprovador", "menu": False},
}


def _dados(**extra):
    return definicao_bruta(paineis=copy.deepcopy(PAINEIS), **extra)


def _erros(dados):
    with pytest.raises(DefinicaoInvalida) as exc:
        construir(dados)
    return exc.value.erros


def test_paineis_sao_lidos_na_ordem():
    d = construir(_dados())
    assert list(d.paineis) == ["conferencia", "aprovacao"]
    p = d.paineis["conferencia"]
    assert (p.estados, p.papel, p.url, p.secao, p.menu) == (("em_conferencia",), "conferente", "x:conferencia", "controle", True)
    assert d.paineis["aprovacao"].menu is False


def test_estado_por_rotulo_ignora_caixa():
    d = construir(_dados())
    assert d.estado_por_rotulo("em conferência").codigo == "em_conferencia"
    assert d.estado_por_rotulo("inexistente") is None


@pytest.mark.parametrize("mudanca, trecho", [
    (lambda d: d["paineis"]["conferencia"].update(estados=[]), "'estados' vazio"),
    (lambda d: d["paineis"]["conferencia"].update(estados=["fantasma"]), "estado 'fantasma' não existe"),
    (lambda d: d["paineis"]["conferencia"].pop("papel"), "'papel' é obrigatório"),
    (lambda d: d["paineis"]["conferencia"].update(papel="tesoureiro"), "papel 'tesoureiro' não declarado"),
    (lambda d: d["estados"]["conferido"].update(cor="roxo"), "cor 'roxo' inválida"),
])
def test_validacao(mudanca, trecho):
    dados = _dados()
    mudanca(dados)
    erros = _erros(dados)
    assert any(trecho in e for e in erros), erros


def test_overlay_adiciona_altera_e_remove_paineis():
    overlay = {
        "adicionar_paineis": {"rascunhos": {"titulo": "Rascunhos", "estados": ["rascunho"], "papel": "solicitante"}},
        "alterar_paineis": {"conferencia": {"titulo": "Conferir"}},
        "remover_paineis": ["aprovacao"],
    }
    d = construir(aplicar_overlay(_dados(), overlay))
    assert list(d.paineis) == ["conferencia", "rascunhos"]
    assert d.paineis["conferencia"].titulo == "Conferir"


def test_overlay_que_remove_estado_tira_o_estado_dos_paineis():
    dados = _dados()
    dados["paineis"]["conferencia"]["estados"] = ["em_conferencia", "cancelado"]
    overlay = {"remover_estados": ["cancelado"], "remover_transicoes": ["cancelar"]}
    d = construir(aplicar_overlay(dados, overlay))
    assert d.paineis["conferencia"].estados == ("em_conferencia",)


@pytest.mark.parametrize("overlay, trecho", [
    ({"adicionar_paineis": {"conferencia": {}}}, "já existe"),
    ({"alterar_paineis": {"nada": {}}}, "painel 'nada' não existe"),
    ({"remover_paineis": ["nada"]}, "painel 'nada' não existe"),
])
def test_overlay_de_paineis_invalido(overlay, trecho):
    with pytest.raises(DefinicaoInvalida) as exc:
        aplicar_overlay(_dados(), overlay)
    assert any(trecho in e for e in exc.value.erros), exc.value.erros
