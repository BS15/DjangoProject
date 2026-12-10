"""Contas fixas: cadastro, edição, inativação e vínculo da fatura mensal ao processo.

Código: ``apps/pagamentos/views/support/contas_fixas/actions.py``.
"""

from datetime import date

import pytest
from django.urls import reverse

from apps.pagamentos.domain_models import ContaFixa, EstadoProcesso, FaturaMensal
from tests.conftest import mensagens

pytestmark = pytest.mark.django_db


@pytest.fixture
def operador(personas):
    return personas["operador"]


@pytest.fixture
def conta(builder):
    return ContaFixa.objects.create(
        credor=builder.credor(tipo="PJ"),
        referencia="Energia - Sede",
        dia_vencimento=10,
        data_inicio=date(2026, 1, 1),
    )


def _dados(credor, **extra):
    dados = {
        "credor": credor.pk,
        "referencia": "Internet - Sede",
        "dia_vencimento": "15",
        "data_inicio": "2026-01-01",
        "ativa": "on",
    }
    dados.update(extra)
    return dados


def test_cadastra_conta_fixa(operador, builder):
    credor = builder.credor(tipo="PJ")
    resposta = operador.post(
        reverse("pagamentos:add_conta_fixa_action"), _dados(credor)
    )
    assert resposta.url == reverse("pagamentos:contas_fixas_list")
    conta = ContaFixa.objects.get(credor=credor)
    assert conta.dia_vencimento == 15 and conta.ativa


@pytest.mark.parametrize("dia", ["0", "32"])
def test_dia_de_vencimento_fora_do_mes_e_recusado(operador, builder, dia):
    credor = builder.credor(tipo="PJ")
    resposta = operador.post(
        reverse("pagamentos:add_conta_fixa_action"),
        _dados(credor, dia_vencimento=dia),
        follow=True,
    )
    assert any("Erro ao cadastrar" in m for m in mensagens(resposta))
    assert not ContaFixa.objects.filter(credor=credor).exists()


def test_edita_e_recusa_edicao_invalida(operador, conta):
    url = reverse("pagamentos:edit_conta_fixa_action", args=[conta.pk])
    operador.post(
        url, _dados(conta.credor, referencia="Energia - Delegacia", dia_vencimento="20")
    )
    conta.refresh_from_db()
    assert (conta.referencia, conta.dia_vencimento) == ("Energia - Delegacia", 20)
    resposta = operador.post(url, _dados(conta.credor, referencia=""))
    assert resposta.url == reverse("pagamentos:conta_fixa_edit_detail", args=[conta.pk])
    conta.refresh_from_db()
    assert conta.referencia == "Energia - Delegacia"


@pytest.mark.parametrize(
    "periodo, query",
    [
        ({"mes": "3", "ano": "2026"}, "?mes=3&ano=2026"),
        (
            {"mes": "15", "ano": "1990"},
            "?mes=12&ano=2000",
        ),  # limitado ao intervalo válido
        ({"mes": "x"}, ""),
    ],
)
def test_inativar_preserva_o_periodo_do_painel(operador, conta, periodo, query):
    resposta = operador.post(
        reverse("pagamentos:excluir_conta_fixa_action", args=[conta.pk]), periodo
    )
    conta.refresh_from_db()
    assert not conta.ativa
    assert resposta.url == reverse("pagamentos:contas_fixas_list") + query


def test_vincular_fatura_ao_processo(operador, conta, builder):
    fatura = FaturaMensal.objects.create(
        conta_fixa=conta, mes_referencia=date(2026, 3, 1)
    )
    url = reverse("pagamentos:vincular_processo_fatura_action", args=[fatura.pk])
    resposta = operador.post(url, {"mes": "3", "ano": "2026"}, follow=True)
    assert any("Informe o ID do processo" in m for m in mensagens(resposta))
    processo = builder.criar(EstadoProcesso.A_EMPENHAR)
    operador.post(url, {"processo_id": processo.pk})
    fatura.refresh_from_db()
    assert fatura.processo_vinculado == processo


def test_somente_contas_a_pagar(personas, conta):
    assert (
        personas["sem_permissao"]
        .post(reverse("pagamentos:excluir_conta_fixa_action", args=[conta.pk]))
        .status_code
        == 403
    )
    conta.refresh_from_db()
    assert conta.ativa
