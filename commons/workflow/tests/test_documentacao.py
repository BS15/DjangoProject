"""Documentação gerada a partir das definições de workflow (commons/workflow/documentacao.py)."""

from pathlib import Path

import pytest
from django.conf import settings

from commons.workflow.definicao import construir
from commons.workflow.documentacao import (
    atualizar,
    atualizar_texto,
    carregar_acervo,
    diagrama,
    tabela_diferencas,
    workflows_com_referencia,
)

from .conftest import definicao_bruta

DOCS = Path(settings.BASE_DIR) / "docs"


def test_trechos_gerados_da_documentacao_estao_em_dia():
    """Mudou um YAML de workflow? Rode `python manage.py workflow_documentar` e versione o resultado."""
    desatualizados = [str(p.relative_to(DOCS)) for p in atualizar(DOCS, escrever=False)]
    assert desatualizados == [], f"Rode `python manage.py workflow_documentar`: {desatualizados}"


def test_todo_workflow_carregado_tem_referencia_na_documentacao():
    faltando = sorted(set(carregar_acervo().base) - workflows_com_referencia(DOCS))
    assert faltando == [], f"Workflows sem trecho <!-- workflow-doc:referencia ... --> em docs/: {faltando}"


def test_diagrama_usa_rotulos_marca_inicio_fim_e_classes():
    texto = diagrama(construir(definicao_bruta()))
    assert texto.startswith("stateDiagram-v2")
    assert 'state "Em Conferência" as em_conferencia' in texto
    assert "[*] --> rascunho" in texto
    assert "arquivado --> [*]" in texto
    assert "class aprovado selado" in texto
    assert "class cancelado,arquivado final" in texto


def test_diagrama_resume_transicao_de_muitas_origens():
    bruto = definicao_bruta()
    bruto["transicoes"]["cancelar"] = {"de": "*", "para": "cancelado", "papel": "aprovador",
                                       "exige_justificativa": True}
    texto = diagrama(construir(bruto))
    assert 'state "Qualquer estado não final" as origens_cancelar' in texto
    assert "origens_cancelar --> cancelado : Cancelar" in texto
    assert "rascunho --> cancelado" not in texto


def test_diagrama_escapa_caracteres_do_mermaid():
    bruto = definicao_bruta()
    bruto["estados"]["rascunho"]["rotulo"] = 'Rascunho: "novo"; #1'
    texto = diagrama(construir(bruto))
    assert 'state "Rascunho#58; #quot;novo#quot;#59; #35;1" as rascunho' in texto


def test_diferencas_do_overlay():
    base = construir(definicao_bruta())
    bruto = definicao_bruta()
    bruto["estados"]["revisao"] = {"rotulo": "Revisão"}
    bruto["transicoes"]["enviar"]["para"] = "revisao"
    bruto["transicoes"]["revisar"] = {"de": "revisao", "para": "em_conferencia", "papel": "conferente"}
    tabela = tabela_diferencas(base, construir(bruto))
    assert "| estado `revisao` | acrescentado: Revisão |" in tabela
    assert "| transição `enviar` | destino passa a Revisão |" in tabela
    assert "transição `revisar` | acrescentada: Revisão → Em Conferência (`conferente`)" in tabela


def test_atualizar_texto_reescreve_so_o_trecho_marcado():
    acervo = carregar_acervo()
    texto = "antes\n<!-- workflow-doc:diagrama retencao_imposto -->\nvelho\n<!-- /workflow-doc -->\ndepois\n"
    novo = atualizar_texto(texto, acervo)
    assert novo.startswith("antes\n<!-- workflow-doc:diagrama retencao_imposto -->\n```mermaid\nstateDiagram-v2")
    assert "velho" not in novo
    assert novo.endswith("```\n<!-- /workflow-doc -->\ndepois\n")


def test_alvo_inexistente_falha():
    from commons.workflow.excecoes import DefinicaoInvalida

    with pytest.raises(DefinicaoInvalida):
        atualizar_texto("<!-- workflow-doc:diagrama nao_existe -->\n<!-- /workflow-doc -->", carregar_acervo())
