"""Estado das verbas pelo motor de workflow (``workflows/verba_indenizatoria.yaml``)."""

import uuid
from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError

from apps.cadastros.models import Credor
from apps.verbas_indenizatorias.constants import EstadoVerba
from apps.verbas_indenizatorias.models import (
    AuxilioRepresentacao,
    Diaria,
    Jeton,
    ReembolsoCombustivel,
)
from commons.workflow.models import TransicaoRegistro


def _credor_pf():
    return Credor.objects.create(
        nome=f"Credor {uuid.uuid4().hex[:6]}",
        cpf_cnpj=f"{uuid.uuid4().int % 10**11:011d}",
        tipo="PF",
    )


def _novo_reembolso(processo, beneficiario):
    return ReembolsoCombustivel.objects.create(
        processo=processo,
        beneficiario=beneficiario,
        numero_sequencial=f"R-{uuid.uuid4().hex[:6]}",
        data_saida=date(2026, 4, 1),
        data_retorno=date(2026, 4, 2),
        cidade_origem="Florianopolis",
        cidade_destino="Sao Jose",
        distancia_km=Decimal("10.00"),
        preco_combustivel=Decimal("6.00"),
        valor_total=Decimal("60.00"),
    )


def _novo_jeton(processo, beneficiario):
    return Jeton.objects.create(
        processo=processo,
        beneficiario=beneficiario,
        numero_sequencial=f"J-{uuid.uuid4().hex[:6]}",
        reuniao="2026/1",
        data_evento=date(2026, 4, 1),
        local_evento="Sede",
        valor_total=Decimal("500.00"),
    )


def _novo_auxilio(processo, beneficiario):
    return AuxilioRepresentacao.objects.create(
        processo=processo,
        beneficiario=beneficiario,
        numero_sequencial=f"A-{uuid.uuid4().hex[:6]}",
        objetivo="Representacao institucional",
        data_evento=date(2026, 4, 1),
        local_evento="Plenario",
        valor_total=Decimal("400.00"),
    )


def _nova_diaria(processo, beneficiario):
    return Diaria.objects.create(
        processo=processo,
        beneficiario=beneficiario,
        tipo_solicitacao="INICIAL",
        data_saida=date(2026, 4, 1),
        data_retorno=date(2026, 4, 2),
        cidade_origem="Florianopolis",
        cidade_destino="Brasilia",
        objetivo="Reuniao institucional",
        quantidade_diarias=Decimal("1.0"),
    )


def _gestor():
    return get_user_model().objects.create_user(username=f"g_{uuid.uuid4().hex[:6]}", is_superuser=True)


@pytest.mark.django_db
@pytest.mark.parametrize("builder", [_novo_reembolso, _novo_jeton, _novo_auxilio, _nova_diaria])
def test_verba_nasce_em_rascunho_com_registro_de_inicio(processo_factory, builder):
    verba = builder(None, _credor_pf())

    verba.refresh_from_db()
    assert verba.estado == EstadoVerba.RASCUNHO
    assert verba.rotulo_estado == "RASCUNHO"
    assert verba.workflow_versao == "1"
    assert TransicaoRegistro.objects.filter(object_id=verba.pk, estado_destino=EstadoVerba.RASCUNHO).exists()


@pytest.mark.django_db
@pytest.mark.parametrize("builder", [_novo_reembolso, _novo_jeton, _novo_auxilio])
def test_solicitar_e_autorizar_pelo_motor(processo_factory, builder):
    verba = builder(None, _credor_pf())
    gestor = _gestor()

    verba.transicionar("solicitar", gestor)
    assert verba.estado == EstadoVerba.SOLICITADA
    verba.transicionar("autorizar", gestor)
    verba.refresh_from_db()
    assert verba.estado == EstadoVerba.APROVADA


@pytest.mark.django_db
def test_solicitar_e_autorizar_sincronizam_autorizada_da_diaria(processo_factory):
    diaria = _nova_diaria(None, _credor_pf())
    gestor = _gestor()

    diaria.transicionar("solicitar", gestor)
    diaria.refresh_from_db()
    assert diaria.autorizada is False

    diaria.transicionar("autorizar", gestor)
    diaria.refresh_from_db()
    assert diaria.estado == EstadoVerba.APROVADA
    assert diaria.autorizada is True


@pytest.mark.django_db
def test_estado_nao_muda_por_atribuicao_direta(processo_factory):
    reembolso = _novo_reembolso(None, _credor_pf())

    reembolso.estado = EstadoVerba.PAGA
    with pytest.raises(ValidationError):
        reembolso.save()


@pytest.mark.django_db
def test_salto_fora_do_grafo_e_recusado(processo_factory):
    diaria = _nova_diaria(None, _credor_pf())

    with pytest.raises(ValidationError):
        diaria.transicionar("revisar", _gestor())
    diaria.refresh_from_db()
    assert diaria.estado == EstadoVerba.RASCUNHO


@pytest.mark.django_db
def test_pagar_e_automatica_e_nao_aceita_usuario(processo_factory):
    jeton = _novo_jeton(None, _credor_pf())

    with pytest.raises(ValidationError):
        jeton.transicionar("pagar_vinculo_direto", _gestor())
    jeton.transicionar("pagar_vinculo_direto", None, automatica=True)
    assert jeton.estado == EstadoVerba.PAGA


@pytest.mark.django_db
def test_diaria_nao_usa_pagamento_por_vinculo_direto(processo_factory):
    diaria = _nova_diaria(None, _credor_pf())

    with pytest.raises(ValidationError):
        diaria.transicionar("pagar_vinculo_direto", None, automatica=True)
