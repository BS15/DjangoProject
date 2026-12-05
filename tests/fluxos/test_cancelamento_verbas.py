"""Cancelamento de verbas pela interface (docs/fluxos/cancelamento.md §2).

Todas as verbas usam o serviço canônico ``cancelar_verba``; o jeton seguia por uma cópia
divergente (status ``CANCELADA - ANULADA`` e campos de devolução com nomes errados).
"""

from datetime import date
from decimal import Decimal

import pytest
from django.urls import reverse

from apps.pagamentos.domain_models import (
    CancelamentoProcessual,
    DevolucaoProcessual,
    ProcessoStatus,
    StatusChoicesProcesso,
)
from apps.verbas_indenizatorias.models import Jeton
from tests.conftest import ProcessoBuilder, pdf_upload, status_de

pytestmark = pytest.mark.django_db


@pytest.fixture
def jeton_pago(db):
    builder = ProcessoBuilder()
    processo = builder.criar(ProcessoStatus.A_PAGAR_AUTORIZADO)
    jeton = Jeton.objects.create(
        processo=processo, beneficiario=builder.credor(tipo="PF"), numero_sequencial="J-1",
        reuniao="2026/1", data_evento=date(2026, 4, 1), valor_total=Decimal("500.00"),
    )
    jeton.definir_status("PAGA")
    # O vínculo só é permitido antes do pagamento; o processo é pago depois.
    processo.status = StatusChoicesProcesso.objects.get_or_create(
        opcao_status=ProcessoStatus.PAGO_EM_CONFERENCIA)[0]
    processo.save(update_fields=["status"])
    return jeton


@pytest.fixture
def gestor_jetons(persona_factory):
    return persona_factory("jetons", perms=["verbas_indenizatorias.pode_gerenciar_jetons"])


def _cancelar(persona, jeton, **dados):
    return persona.post(reverse("verbas_indenizatorias:cancelar_jeton_action", args=[jeton.pk]),
                        {"justificativa": "Sessão não realizada", **dados})


def test_jeton_pago_cancelado_com_devolucao(jeton_pago, gestor_jetons):
    resposta = _cancelar(gestor_jetons, jeton_pago, valor_devolvido="500,00", data_devolucao="2026-04-10",
                         motivo_devolucao="Sessão cancelada", comprovante_devolucao=pdf_upload("gru.pdf"))
    assert resposta.status_code == 302
    jeton_pago.refresh_from_db()
    assert jeton_pago.status.status_choice == ProcessoStatus.CANCELADO_ANULADO
    assert status_de(jeton_pago.processo) == ProcessoStatus.CANCELADO_ANULADO
    devolucao = DevolucaoProcessual.objects.get(processo=jeton_pago.processo)
    assert devolucao.motivo == "Sessão cancelada"
    assert CancelamentoProcessual.objects.get(jeton=jeton_pago).tipo == CancelamentoProcessual.TIPO_JETON


def test_jeton_pago_sem_devolucao_e_recusado(jeton_pago, gestor_jetons):
    _cancelar(gestor_jetons, jeton_pago)
    jeton_pago.refresh_from_db()
    assert jeton_pago.status.status_choice == "PAGA"
    assert not CancelamentoProcessual.objects.filter(jeton=jeton_pago).exists()
