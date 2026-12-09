"""Jetons e auxílios de representação pelas telas: cadastro, solicitação, autorização e cancelamento.

Código: ``apps/verbas_indenizatorias/views/jetons/actions.py`` e ``.../auxilios/actions.py``.
"""

from datetime import date
from decimal import Decimal

import pytest
from django.urls import reverse

from apps.verbas_indenizatorias.constants import EstadoVerba
from apps.verbas_indenizatorias.models import AuxilioRepresentacao, Jeton
from tests.conftest import mensagens

pytestmark = pytest.mark.django_db

TIPOS = {
    "jeton": {
        "modelo": Jeton,
        "perm": "verbas_indenizatorias.pode_gerenciar_jetons",
        "extra": {"reuniao": "2026/1"},
    },
    "auxilio": {
        "modelo": AuxilioRepresentacao,
        "perm": "verbas_indenizatorias.pode_gerenciar_auxilios",
        "extra": {"objetivo": "Representação em audiência pública"},
    },
}


@pytest.fixture(params=sorted(TIPOS))
def tipo(request):
    return request.param


@pytest.fixture
def gestor(tipo, persona_factory):
    return persona_factory(f"gestor_{tipo}", perms=[TIPOS[tipo]["perm"]])


def _url(tipo, acao, *args):
    return reverse(f"verbas_indenizatorias:{acao.format(t=tipo)}", args=args)


def _cadastrar(tipo, gestor, builder, **extra):
    dados = {
        "numero_sequencial": "N-1",
        "beneficiario": builder.credor(tipo="PF").pk,
        "data_evento": "2026-04-01",
        "local_evento": "Sede",
        "valor_total": "500.00",
        **TIPOS[tipo]["extra"],
    }
    dados.update(extra)
    return gestor.post(_url(tipo, "add_{t}_action"), dados)


def _verba(tipo, builder):
    return TIPOS[tipo]["modelo"].objects.create(
        beneficiario=builder.credor(tipo="PF"),
        numero_sequencial="N-2",
        data_evento=date(2026, 4, 1),
        valor_total=Decimal("500.00"),
        **TIPOS[tipo]["extra"],
    )


def _estado(obj):
    obj.refresh_from_db()
    return obj.estado


def test_cadastro_valido_abre_o_detalhe(tipo, gestor, builder):
    resposta = _cadastrar(tipo, gestor, builder)
    verba = TIPOS[tipo]["modelo"].objects.get()
    assert resposta.url == _url(tipo, "{t}_detail", verba.pk)
    assert verba.valor_total == Decimal("500.00")


def test_cadastro_invalido_volta_ao_formulario(tipo, gestor, builder):
    resposta = _cadastrar(tipo, gestor, builder, valor_total="abc")
    assert resposta.url == _url(tipo, "{t}_create")
    assert not TIPOS[tipo]["modelo"].objects.exists()


def test_solicitar_e_autorizar(tipo, gestor, builder):
    verba = _verba(tipo, builder)
    gestor.post(_url(tipo, "solicitar_autorizacao_{t}_action", verba.pk))
    assert _estado(verba) == EstadoVerba.SOLICITADA
    resposta = gestor.post(_url(tipo, "autorizar_{t}_action", verba.pk), follow=True)
    assert _estado(verba) == EstadoVerba.APROVADA
    assert any("autorizado" in m.lower() for m in mensagens(resposta))


def test_autorizar_fora_de_ordem_mostra_o_motivo(tipo, gestor, builder):
    verba = _verba(tipo, builder)
    resposta = gestor.post(_url(tipo, "autorizar_{t}_action", verba.pk), follow=True)
    assert _estado(verba) == EstadoVerba.RASCUNHO
    assert any("não permitida" in m for m in mensagens(resposta))


def test_cancelar_exige_justificativa(tipo, gestor, builder):
    verba = _verba(tipo, builder)
    resposta = gestor.post(
        _url(tipo, "cancelar_{t}_action", verba.pk), {"justificativa": " "}
    )
    assert resposta.url == _url(tipo, "cancelar_{t}_spoke", verba.pk)
    assert _estado(verba) == EstadoVerba.RASCUNHO


def test_cancelar_com_justificativa(tipo, persona_factory, builder):
    verba = _verba(tipo, builder)
    cliente = persona_factory(
        f"backoffice_{tipo}",
        grupos=["FUNCIONARIO(A) CONTAS A PAGAR"],
        perms=[TIPOS[tipo]["perm"]],
    )
    resposta = cliente.post(
        _url(tipo, "cancelar_{t}_action", verba.pk),
        {"justificativa": "Evento desmarcado."},
        follow=True,
    )
    assert _estado(verba) == EstadoVerba.CANCELADO, mensagens(resposta)


def test_sem_permissao_do_tipo(tipo, personas, builder):
    assert (
        personas["sem_permissao"].post(_url(tipo, "add_{t}_action"), {}).status_code
        == 403
    )
