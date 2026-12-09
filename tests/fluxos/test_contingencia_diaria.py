"""Contingência de diária: retificação de campo fora do fluxo, com análise e trilha.

Código: ``apps/verbas_indenizatorias/services/contingencia.py`` e
``apps/verbas_indenizatorias/views/diarias/support/contingencia/actions.py``.
"""

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse

from apps.verbas_indenizatorias.constants import EstadoVerba
from apps.verbas_indenizatorias.models import ContingenciaDiaria
from apps.verbas_indenizatorias.services import contingencia as servico
from tests.conftest import mensagens
from tests.fabricas_verbas import diaria_veiculo_proprio

pytestmark = pytest.mark.django_db


@pytest.fixture
def operador(personas):
    return personas["operador"]


@pytest.fixture
def diaria(builder):
    return diaria_veiculo_proprio(builder.credor(tipo="PF"), estado=EstadoVerba.PAGA)


def _abrir(operador, diaria, **extra):
    dados = {
        "campo_corrigido": "cidade_destino",
        "valor_anterior": "CHAPECO",
        "valor_proposto": "XANXERE",
        "justificativa": "Destino digitado errado no pedido.",
    }
    dados.update(extra)
    return operador.post(
        reverse(
            "verbas_indenizatorias:add_contingencia_diaria_action", args=[diaria.pk]
        ),
        dados,
        follow=True,
    )


def _analisar(cliente, contingencia, **dados):
    return cliente.post(
        reverse(
            "verbas_indenizatorias:analisar_contingencia_diaria_action",
            args=[contingencia.pk],
        ),
        dados,
        follow=True,
    )


def test_abrir_e_aprovar_aplica_a_correcao_em_diaria_paga(operador, personas, diaria):
    msgs = mensagens(_abrir(operador, diaria))
    contingencia = ContingenciaDiaria.objects.get(diaria=diaria)
    assert contingencia.status == "PENDENTE_SUPERVISOR"
    assert any(f"Contingencia #{contingencia.pk} aberta" in m for m in msgs)
    diaria.refresh_from_db()
    assert diaria.cidade_destino == "CHAPECO"  # nada muda antes da aprovação

    msgs = mensagens(
        _analisar(personas["supervisor"], contingencia, action="aprovar", parecer="ok")
    )
    assert any("aprovada e aplicada" in m for m in msgs)
    contingencia.refresh_from_db()
    diaria.refresh_from_db()
    assert (
        contingencia.status == "APROVADA"
        and contingencia.aprovado_por == personas["supervisor"].user
    )
    assert diaria.cidade_destino == "XANXERE"


def test_campo_fora_da_lista_e_recusado(operador, diaria):
    msgs = mensagens(
        _abrir(operador, diaria, campo_corrigido="valor_total", valor_proposto="1")
    )
    assert msgs and not ContingenciaDiaria.objects.exists()
    with pytest.raises(ValidationError, match="não pode ser retificado"):
        servico.criar_contingencia_diaria(
            diaria, operador.user, "valor_total", "1", "x"
        )


def test_rejeitar_exige_parecer_e_nao_altera_a_diaria(operador, personas, diaria):
    _abrir(operador, diaria)
    contingencia = ContingenciaDiaria.objects.get()
    msgs = mensagens(_analisar(personas["supervisor"], contingencia, action="rejeitar"))
    assert any("parecer e obrigatorio" in m for m in msgs)
    contingencia.refresh_from_db()
    assert contingencia.status == "PENDENTE_SUPERVISOR"

    _analisar(
        personas["supervisor"], contingencia, action="rejeitar", parecer="Sem lastro."
    )
    contingencia.refresh_from_db()
    diaria.refresh_from_db()
    assert contingencia.status == "REJEITADA" and diaria.cidade_destino == "CHAPECO"


def test_contingencia_finalizada_nao_e_reanalisada(operador, personas, diaria):
    _abrir(operador, diaria)
    contingencia = ContingenciaDiaria.objects.get()
    _analisar(personas["supervisor"], contingencia, action="aprovar")
    msgs = mensagens(
        _analisar(personas["supervisor"], contingencia, action="rejeitar", parecer="x")
    )
    assert any("ja foi finalizada" in m for m in msgs)
    contingencia.refresh_from_db()
    assert contingencia.status == "APROVADA"
    assert servico.aprovar_contingencia_diaria(contingencia, operador.user) == (
        False,
        "Esta contingência não está pendente de aprovação.",
    )
    assert servico.rejeitar_contingencia_diaria(contingencia, operador.user)[0] is False


def test_acao_desconhecida(operador, personas, diaria):
    _abrir(operador, diaria)
    msgs = mensagens(
        _analisar(
            personas["supervisor"], ContingenciaDiaria.objects.get(), action="apagar"
        )
    )
    assert any("Acao invalida" in m for m in msgs)


def test_aplicacao_recusa_campo_que_saiu_da_lista(operador, diaria):
    contingencia = servico.criar_contingencia_diaria(
        diaria, operador.user, "objetivo", "Novo objetivo", "x"
    )
    ContingenciaDiaria.objects.filter(pk=contingencia.pk).update(
        campo_corrigido="valor_total"
    )
    contingencia.refresh_from_db()
    sucesso, erro = servico.aprovar_contingencia_diaria(contingencia, operador.user)
    assert not sucesso and "não está na lista" in erro


@pytest.mark.parametrize(
    "campo, valor, trecho",
    [
        ("proponente_id", "abc", "código numérico"),
        ("meio_de_transporte_id", "999999", "não encontrado"),
    ],
)
def test_chave_estrangeira_invalida_e_recusada_sem_500(
    operador, personas, diaria, campo, valor, trecho
):
    _abrir(operador, diaria, campo_corrigido=campo, valor_proposto=valor)
    contingencia = ContingenciaDiaria.objects.get()
    resposta = _analisar(personas["supervisor"], contingencia, action="aprovar")
    assert resposta.status_code == 200
    assert any(trecho in m for m in mensagens(resposta))
    contingencia.refresh_from_db()
    assert contingencia.status == "PENDENTE_SUPERVISOR"


def test_chave_estrangeira_valida_e_aplicada(operador, personas, diaria):
    _abrir(
        operador,
        diaria,
        campo_corrigido="proponente_id",
        valor_proposto=str(personas["operador"].user.pk),
    )
    _analisar(
        personas["supervisor"], ContingenciaDiaria.objects.get(), action="aprovar"
    )
    diaria.refresh_from_db()
    assert diaria.proponente_id == personas["operador"].user.pk


def test_sem_permissao_nao_abre(personas, diaria):
    resposta = personas["sem_permissao"].post(
        reverse(
            "verbas_indenizatorias:add_contingencia_diaria_action", args=[diaria.pk]
        ),
        {},
    )
    assert resposta.status_code == 403
