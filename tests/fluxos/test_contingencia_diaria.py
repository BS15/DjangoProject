"""Contingência de diária: retificação de campo fora do fluxo, pela contingência geral.

Código: ``apps/pagamentos/contingencias.py`` (ciclo, ``workflows/contingencia.yaml``),
``apps/verbas_indenizatorias/services/contingencia.py`` (campos da diária) e
``apps/verbas_indenizatorias/views/diarias/support/contingencia/actions.py`` (abertura).
"""

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse

from apps.pagamentos import contingencias
from apps.pagamentos.domain_models import Contingencia
from apps.verbas_indenizatorias.constants import EstadoVerba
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
        reverse("verbas_indenizatorias:add_contingencia_diaria_action", args=[diaria.pk]),
        dados,
        follow=True,
    )


def _analisar(cliente, contingencia, **dados):
    return cliente.post(
        reverse("pagamentos:analisar_contingencia_action", args=[contingencia.pk]), dados, follow=True,
    )


def _da_diaria(diaria):
    return Contingencia.objects.get(object_id=diaria.pk, content_type__model="diaria")


def test_diaria_paga_passa_por_supervisao_e_ordenador_e_a_correcao_e_aplicada(operador, personas, diaria):
    msgs = mensagens(_abrir(operador, diaria))
    contingencia = _da_diaria(diaria)
    assert contingencia.estado == "em_analise"
    assert contingencia.dados_propostos == {"cidade_destino": "XANXERE"}
    assert contingencia.dados_anteriores == {"cidade_destino": "CHAPECO"}
    assert any(f"Contingência #{contingencia.pk} aberta" in m for m in msgs)
    assert contingencias.etapas_aplicaveis(contingencia) == ["aprovar_supervisor", "aprovar_ordenador"]

    _analisar(personas["supervisor"], contingencia, action="aprovar", parecer="ok")
    diaria.refresh_from_db()
    assert diaria.cidade_destino == "CHAPECO"  # nada muda antes da cadeia completa

    _analisar(personas["ordenador"], contingencia, action="aprovar", parecer="ok")
    contingencia.refresh_from_db()
    diaria.refresh_from_db()
    assert contingencia.estado == "aprovada"
    assert diaria.cidade_destino == "XANXERE"
    assert contingencia.pareceres[0].usuario == personas["supervisor"].user


def test_diaria_nao_autorizada_so_passa_pela_supervisao(operador, personas, builder):
    diaria = diaria_veiculo_proprio(builder.credor(tipo="PF"), estado=EstadoVerba.SOLICITADA)
    _abrir(operador, diaria)
    contingencia = _da_diaria(diaria)
    assert contingencias.etapas_aplicaveis(contingencia) == ["aprovar_supervisor"]
    _analisar(personas["supervisor"], contingencia, action="aprovar")
    diaria.refresh_from_db()
    assert diaria.cidade_destino == "XANXERE"


def test_campo_fora_da_lista_e_recusado(operador, diaria):
    msgs = mensagens(_abrir(operador, diaria, campo_corrigido="valor_total", valor_proposto="1"))
    assert msgs and not Contingencia.objects.exists()
    with pytest.raises(ValidationError, match="não pode ser retificado"):
        contingencias.abrir(alvo=diaria, usuario=operador.user, justificativa="x",
                            dados_propostos={"valor_total": "1"})


def test_rejeitar_exige_parecer_e_nao_altera_a_diaria(operador, personas, diaria):
    _abrir(operador, diaria)
    contingencia = _da_diaria(diaria)
    msgs = mensagens(_analisar(personas["supervisor"], contingencia, action="rejeitar"))
    assert any("justificativa" in m for m in msgs)
    contingencia.refresh_from_db()
    assert contingencia.estado == "em_analise"

    _analisar(personas["supervisor"], contingencia, action="rejeitar", parecer="Sem lastro.")
    contingencia.refresh_from_db()
    diaria.refresh_from_db()
    assert contingencia.estado == "rejeitada" and diaria.cidade_destino == "CHAPECO"


def test_contingencia_finalizada_nao_e_reanalisada(operador, personas, diaria):
    _abrir(operador, diaria)
    contingencia = _da_diaria(diaria)
    _analisar(personas["supervisor"], contingencia, action="rejeitar", parecer="Não.")
    msgs = mensagens(_analisar(personas["supervisor"], contingencia, action="aprovar"))
    assert any("Não há aprovação pendente" in m for m in msgs)
    contingencia.refresh_from_db()
    assert contingencia.estado == "rejeitada"


def test_acao_desconhecida(operador, personas, diaria):
    _abrir(operador, diaria)
    msgs = mensagens(_analisar(personas["supervisor"], _da_diaria(diaria), action="apagar"))
    assert any("Ação inválida" in m for m in msgs)


@pytest.mark.parametrize(
    "campo, valor, trecho",
    [
        ("proponente_id", "abc", "código numérico"),
        ("meio_de_transporte_id", "999999", "não encontrado"),
    ],
)
def test_chave_estrangeira_invalida_e_recusada_na_abertura(operador, diaria, campo, valor, trecho):
    resposta = _abrir(operador, diaria, campo_corrigido=campo, valor_proposto=valor)
    assert resposta.status_code == 200
    assert any(trecho in m for m in mensagens(resposta))
    assert not Contingencia.objects.exists()


def test_chave_estrangeira_valida_e_aplicada(operador, personas, diaria):
    _abrir(operador, diaria, campo_corrigido="proponente_id", valor_proposto=str(personas["operador"].user.pk))
    contingencia = _da_diaria(diaria)
    _analisar(personas["supervisor"], contingencia, action="aprovar")
    _analisar(personas["ordenador"], contingencia, action="aprovar")
    diaria.refresh_from_db()
    assert diaria.proponente_id == personas["operador"].user.pk


def test_sem_permissao_nao_abre(personas, diaria):
    resposta = personas["sem_permissao"].post(
        reverse("verbas_indenizatorias:add_contingencia_diaria_action", args=[diaria.pk]), {},
    )
    assert resposta.status_code == 403
