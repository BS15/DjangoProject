"""Navegação e filas derivadas de ``workflows/processo_pagamento.yaml``."""

import pytest
from django.template import Context, Template
from django.test import RequestFactory

from apps.pagamentos.domain_models.processos import StatusProcesso
from commons.ui.fluxo import (
    PROCESSO_PAGAMENTO,
    contagens_por_rotulo,
    filtro_painel,
    paineis_do_usuario,
    rotulos_do_painel,
)

pytestmark = pytest.mark.django_db


def _codigos(etapas):
    return [e.painel.codigo for e in etapas]


def test_rotulos_do_painel_inexistente():
    with pytest.raises(LookupError):
        rotulos_do_painel(PROCESSO_PAGAMENTO, "nao_existe")


def test_paineis_por_papel(personas):
    contador = _codigos(paineis_do_usuario(personas["contador"].user, PROCESSO_PAGAMENTO, "controle"))
    assert "contabilizacao" in contador and "conselho" not in contador
    assert "conselho" in _codigos(paineis_do_usuario(personas["conselheiro"].user, PROCESSO_PAGAMENTO, "controle"))
    tudo = _codigos(paineis_do_usuario(personas["admin"].user, PROCESSO_PAGAMENTO))
    assert "lancamento_bancario" not in tudo  # menu: false
    assert {"a_empenhar", "contas_a_pagar", "arquivamento"} <= set(tudo)


def test_sem_permissao_ve_so_paineis_de_papel_aberto(personas):
    """Papel sem permissões nem grupos (fiscal de contrato) vale para qualquer usuário autenticado."""
    etapas = _codigos(paineis_do_usuario(personas["sem_permissao"].user, PROCESSO_PAGAMENTO))
    assert "contas_a_pagar" not in etapas and "arquivamento" not in etapas


def test_filtro_e_contagens(builder):
    builder.criar(status=StatusProcesso.A_PAGAR_AUTORIZADO)
    builder.criar(status=StatusProcesso.A_PAGAR_PENDENTE_AUTORIZACAO)
    builder.criar(status=StatusProcesso.ARQUIVADO)
    from apps.pagamentos.models import Processo

    assert Processo.objects.filter(filtro_painel(PROCESSO_PAGAMENTO, "contas_a_pagar")).count() == 2
    contagens = contagens_por_rotulo(PROCESSO_PAGAMENTO)
    assert contagens[StatusProcesso.A_PAGAR_AUTORIZADO.upper()] == 1
    assert StatusProcesso.ARQUIVADO.upper() not in contagens  # estado final fora dos painéis de menu


def _render_sidebar(user, secao):
    request = RequestFactory().get("/")
    request.user = user
    tpl = Template('{% load ui_fluxo %}{% etapas_do_usuario "processo_pagamento" secao %}')
    return tpl.render(Context({"request": request, "secao": secao})), request


def test_tag_lista_etapas_com_totais_e_consulta_uma_vez(personas, builder, django_assert_num_queries):
    builder.criar(status=StatusProcesso.A_PAGAR_AUTORIZADO)
    user = personas["admin"].user
    html, request = _render_sidebar(user, "pagamento")
    assert 'data-etapa="contas_a_pagar"' in html and ">1</span>" in html
    with django_assert_num_queries(0):
        Template('{% load ui_fluxo %}{% etapas_do_usuario "processo_pagamento" "controle" %}').render(
            Context({"request": request})
        )


def test_tag_anonimo_nao_renderiza():
    from django.contrib.auth.models import AnonymousUser

    html, _ = _render_sidebar(AnonymousUser(), "pagamento")
    assert "data-etapa" not in html
