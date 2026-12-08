"""Segregação de funções (configurável; CRECI-SC: ligada): quem lançou o pagamento ou registrou o
comprovante não confere o mesmo processo. Desligada, nada muda."""

import pytest
from django.contrib.contenttypes.models import ContentType
from django.urls import reverse

from apps.pagamentos.domain_models import EstadoProcesso
from commons.workflow.api import get_workflow
from commons.workflow.models import TransicaoRegistro
from tests.conftest import status_de

pytestmark = pytest.mark.django_db
S = EstadoProcesso


def _pagou(processo, usuario):
    """Registra que ``usuario`` registrou o comprovante (como a tramitação grava)."""
    TransicaoRegistro.objects.create(
        content_type=ContentType.objects.get_for_model(processo), object_id=processo.pk,
        workflow="processo_pagamento", workflow_versao="1", transicao="registrar_comprovante",
        estado_origem=S.LANCADO_AGUARDANDO_COMPROVANTE, estado_destino=S.PAGO_EM_CONFERENCIA, usuario=usuario)


def _conferir(cliente, processo):
    cliente.post(reverse("pagamentos:iniciar_conferencia_action"), {"processo_ids": [processo.pk]})
    return cliente.post(reverse("pagamentos:aprovar_conferencia_action", args=[processo.pk]), follow=True)


@pytest.fixture
def pago(builder, personas):
    processo = builder.em_status(S.PAGO_EM_CONFERENCIA)
    _pagou(processo, personas["operador"].user)
    return processo


def test_ligada_quem_pagou_nao_confere_e_outra_pessoa_confere(settings, pago, personas, persona_factory):
    settings.PAGAMENTOS_CONFERENTE_DIFERENTE_DE_QUEM_PAGOU = True
    operador = personas["operador"]
    bloqueios = get_workflow(pago).verificar(pago, "conferir", operador.user)
    assert any("Segregação de funções" in b and "comprovante" in b.lower() for b in bloqueios)
    assert not get_workflow(pago).verificar(pago, "conferir")  # sem usuário (tela explicando), não se aplica

    _conferir(operador, pago)
    assert status_de(pago) == S.PAGO_EM_CONFERENCIA

    colega = persona_factory("conferente", grupos=["SUPERVISOR(A) CONTAS A PAGAR"])
    _conferir(colega, pago)
    assert status_de(pago) == S.PAGO_A_CONTABILIZAR


def test_desligada_por_padrao(settings, pago, personas):
    assert settings.PAGAMENTOS_CONFERENTE_DIFERENTE_DE_QUEM_PAGOU is False
    _conferir(personas["operador"], pago)
    assert status_de(pago) == S.PAGO_A_CONTABILIZAR
