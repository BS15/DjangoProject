"""Componente de listagem: ``commons/ui/listas.py``, ``commons/ui/status.py`` e ``ui_listas``."""

import re
from types import SimpleNamespace

import pytest
from django.template import Context, Template

from apps.pagamentos.ui import AUTORIZACAO, CONFERENCIA
from apps.verbas_indenizatorias.ui import (
    AUXILIOS,
    JETONS,
    REEMBOLSOS,
    bloqueio_agrupamento,
)
from commons.ui.listas import AcaoLinha, Bloqueio, Coluna, ListaSpec
from commons.ui.status import cor_do_status, rotulo_do_status


def _render(codigo, **ctx):
    return Template("{% load ui_listas %}" + codigo).render(Context(ctx))


def test_coluna_rejeita_tipo_desconhecido_e_template_sem_arquivo():
    with pytest.raises(ValueError):
        Coluna("x", "X", tipo="grafico")
    with pytest.raises(ValueError):
        Coluna("x", "X", tipo="template")


def test_campos_ordenacao_so_inclui_colunas_ordenaveis_e_usa_chave():
    spec = ListaSpec(nome="t", colunas=(
        Coluna("credor.nome", "Credor", ordenar_por="credor__nome"),
        Coluna("n", "N", ordenar_por="n_nota", chave="empenho"),
        Coluna("obs", "Obs"),
    ))
    assert spec.campos_ordenacao == {"credor__nome": "credor__nome", "empenho": "n_nota"}


@pytest.mark.parametrize("spec", [CONFERENCIA, AUTORIZACAO, JETONS, REEMBOLSOS, AUXILIOS])
def test_specs_reais_tem_cabecalho_ordenavel_para_cada_campo(spec):
    html = _render("{% lista_cabecalho spec %}", spec=spec)
    assert set(re.findall(r'data-campo="([^"]+)"', html)) == set(spec.campos_ordenacao)


@pytest.mark.parametrize("rotulo,cor", [
    ("CANCELADO / ANULADO", "danger"),
    ("AUTORIZADA", "success"),
    ("AGUARDANDO LIQUIDAÇÃO", "warning"),
    ("CONFERÊNCIA", "info"),
    ("Em Aberto", "secondary"),
    ("qualquer outro", "secondary"),
])
def test_cor_do_status_por_palavra(rotulo, cor):
    assert cor_do_status(rotulo) == cor


@pytest.mark.parametrize("rotulo,cor", [
    ("A PAGAR - AUTORIZADO", "primary"),   # a palavra-chave diria "success"; vale a definição
    ("arquivado", "dark"),
    ("CANCELADO / ANULADO", "danger"),
    ("APROVADA", "info"),                  # verba_indenizatoria.yaml
])
def test_cor_do_status_vem_da_definicao_de_workflow(rotulo, cor):
    assert cor_do_status(rotulo) == cor


def test_rotulo_do_status_aceita_objeto_fk_e_texto():
    assert rotulo_do_status("PAGO") == "PAGO"
    assert rotulo_do_status(SimpleNamespace(opcao_status="PAGO")) == "PAGO"
    assert rotulo_do_status(SimpleNamespace(status=SimpleNamespace(status_choice="REVISADA"))) == "REVISADA"
    assert rotulo_do_status(None) == ""


def test_status_badge_usa_padrao_quando_sem_status():
    assert "Em Aberto" in _render('{% status_badge obj "Em Aberto" %}', obj=None)
    assert 'class="badge bg-success"' in _render("{% status_badge obj %}", obj="PAGO")


def _verba(pk, status, processo_id=None):
    return SimpleNamespace(
        pk=pk, id=pk, numero_sequencial=f"J{pk}", processo_id=processo_id, processo=None,
        estado=status.lower() if status else "", rotulo_estado=status or "",
        beneficiario=SimpleNamespace(nome="Fulana"), reuniao="Sessão 1", valor_total=10,
    )


def test_bloqueio_de_agrupamento():
    assert bloqueio_agrupamento(_verba(1, "REVISADA")) is None
    assert bloqueio_agrupamento(_verba(2, "SOLICITADA")).icone == "bi-hourglass-split"
    assert bloqueio_agrupamento(_verba(3, None)).icone == "bi-hourglass-split"
    assert bloqueio_agrupamento(_verba(4, "REVISADA", processo_id=9)).icone == "bi-lock"


def test_linhas_marcam_selecionaveis_e_bloqueadas():
    html = _render('{% lista_linhas spec itens lote="jetons" %}', spec=JETONS,
                   itens=[_verba(1, "REVISADA"), _verba(2, "SOLICITADA")])
    assert re.findall(r'name="verbas_selecionadas" value="(\d+)"[^>]*data-lote-item="jetons"', html) == ["1"]
    assert "Aguardando revisão de contas a pagar" in html
    assert "R$ 10,00" in html
    assert "S/ Proc." in html


def test_sem_permissao_nao_ha_selecao_nem_acoes_restritas():
    spec = ListaSpec(nome="t", colunas=(Coluna("id", "#", tipo="id"),),
                     acoes=(AcaoLinha("Abrir", "pagamentos:process_detail"),),
                     bloqueio_lote=lambda item: Bloqueio("bi-lock", "x"))
    html = _render('{% lista_linhas spec itens lote="t" pode_interagir=False %}', spec=spec,
                   itens=[SimpleNamespace(pk=1, id=1)])
    assert "data-lote-item" not in html
    assert "Abrir" not in html
    assert "#1" in html


def test_lista_vazia_ocupa_todas_as_colunas():
    html = _render('{% lista_linhas spec itens lote="jetons" %}', spec=JETONS, itens=[])
    # seleção + 6 colunas + ações
    assert 'colspan="8"' in html
    assert "Nenhum jeton encontrado." in html


def test_cabecalho_recebe_so_alinhamento_da_coluna():
    coluna = Coluna("v", "Valor", tipo="moeda", classe="text-end pe-4 fw-bold text-primary")
    assert coluna.classe_cabecalho == "text-end pe-4"
    html = _render("{% lista_cabecalho spec %}", spec=ListaSpec(nome="t", colunas=(coluna,)))
    assert "text-primary" not in html


def test_truncar_texto_longo():
    spec = ListaSpec(nome="t", colunas=(Coluna("nome", "Nome", truncar=8),))
    html = _render("{% lista_linhas spec itens %}", spec=spec, itens=[SimpleNamespace(pk=1, nome="Fornecedor Grande")])
    assert "…" in html and "Grande" not in html
