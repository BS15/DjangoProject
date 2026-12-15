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


def test_tabelas_mostram_formulario_grupos_e_confirmacao():
    from commons.workflow.documentacao import tabela_papeis, tabela_transicoes

    bruto = definicao_bruta()
    bruto["transicoes"]["arquivar"]["confirmacao"] = "Arquivar?"
    defn = construir(bruto)
    transicoes = tabela_transicoes(defn)
    assert "formulário: parecer, valor_aprovado, modalidade" in transicoes
    assert "confirmação" in transicoes
    assert "quando `campo_igual` (campo: urgente, valor: true)" in transicoes
    papeis = tabela_papeis(defn)
    assert "grupo `APROVADORES`" in papeis and "assina como Presidente" in papeis


def test_diferencas_de_remocao_e_alteracao():
    base = construir(definicao_bruta())
    bruto = definicao_bruta()
    bruto["estados"]["conferido"]["cor"] = "info"
    del bruto["transicoes"]["aprovar_urgente"]
    bruto["transicoes"]["cancelar"]["de"] = ["rascunho", "em_conferencia"]
    bruto["transicoes"]["devolver"]["papel"] = "aprovador"
    bruto["transicoes"]["enviar"]["guardas"] = []
    bruto["papeis"]["revisor"] = {"grupos": ["REVISORES"]}
    bruto["papeis"]["conferente"] = {"grupos": ["OUTRO"]}
    tabela = tabela_diferencas(base, construir(bruto))
    assert "| estado `conferido` | alterado |" in tabela
    assert "| transição `aprovar_urgente` | removida |" in tabela
    assert "deixa de partir de Conferido" in tabela
    assert "papel passa a `aprovador`" in tabela
    assert "guardas alteradas" in tabela
    assert "| papel `revisor` | acrescentado |" in tabela
    assert "| papel `conferente` | mapeamento alterado |" in tabela


def test_tipo_de_trecho_e_instalacao_desconhecidos_falham():
    from commons.workflow.documentacao import gerar
    from commons.workflow.excecoes import DefinicaoInvalida

    acervo = carregar_acervo()
    with pytest.raises(DefinicaoInvalida):
        gerar(acervo, "inexistente", None)
    with pytest.raises(DefinicaoInvalida):
        gerar(acervo, "diagrama", "processo_pagamento@nao_existe")


def test_comando_escreve_e_verifica(tmp_path):
    import io

    from django.core.management import call_command
    from django.core.management.base import CommandError

    arquivo = tmp_path / "f.md"
    arquivo.write_text("<!-- workflow-doc:diagrama retencao_imposto -->\n<!-- /workflow-doc -->\n", encoding="utf-8")
    with pytest.raises(CommandError, match="desatualizada"):
        call_command("workflow_documentar", "--verificar", "--docs", str(tmp_path), stdout=io.StringIO())
    saida = io.StringIO()
    call_command("workflow_documentar", "--docs", str(tmp_path), stdout=saida)
    assert "Atualizados: f.md" in saida.getvalue()
    assert "stateDiagram-v2" in arquivo.read_text(encoding="utf-8")
    saida = io.StringIO()
    call_command("workflow_documentar", "--docs", str(tmp_path), stdout=saida)
    assert "Nada a atualizar" in saida.getvalue()
    saida = io.StringIO()
    call_command("workflow_documentar", "--verificar", "--docs", str(tmp_path), stdout=saida)
    assert "em dia" in saida.getvalue()
