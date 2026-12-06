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
    # Verba paga permanece no processo (o total mantém o valor debitado); o processo não é anulado.
    assert jeton_pago.processo_id is not None
    assert status_de(jeton_pago.processo) == ProcessoStatus.PAGO_EM_CONFERENCIA
    assert CancelamentoProcessual.objects.get(jeton=jeton_pago).processo_id == jeton_pago.processo_id
    devolucao = DevolucaoProcessual.objects.get(processo=jeton_pago.processo)
    assert devolucao.motivo == "Sessão cancelada"
    assert CancelamentoProcessual.objects.get(jeton=jeton_pago).tipo == CancelamentoProcessual.TIPO_JETON


def test_jeton_pago_sem_devolucao_e_recusado(jeton_pago, gestor_jetons):
    _cancelar(gestor_jetons, jeton_pago)
    jeton_pago.refresh_from_db()
    assert jeton_pago.status.status_choice == "PAGA"
    assert not CancelamentoProcessual.objects.filter(jeton=jeton_pago).exists()



# ------------------------------------------------------------------ mesmas regras da diária

def _novo_jeton(builder, processo=None, status="REVISADA", valor="500.00"):
    jeton = Jeton.objects.create(
        processo=processo, beneficiario=builder.credor(tipo="PF"),
        numero_sequencial=f"J-N{Jeton.objects.count() + 1}",
        reuniao="2026/1", data_evento=date(2026, 4, 1), valor_total=Decimal(valor),
    )
    jeton.definir_status(status)
    return jeton


def _processo_verbas(builder, *valores, status=ProcessoStatus.A_PAGAR_PENDENTE_AUTORIZACAO):
    from apps.verbas_indenizatorias.services.vinculos_diaria import (
        recalcular_totais_processo_verbas,
    )

    processo = builder.criar(ProcessoStatus.A_PAGAR_PENDENTE_AUTORIZACAO, tipo="VERBAS INDENIZATÓRIAS")
    jetons = [_novo_jeton(builder, processo=processo, valor=v) for v in valores]
    recalcular_totais_processo_verbas(processo)
    if status != ProcessoStatus.A_PAGAR_PENDENTE_AUTORIZACAO:
        processo.status = StatusChoicesProcesso.objects.get_or_create(opcao_status=status)[0]
        processo.save(update_fields=["status"])
    processo.refresh_from_db()
    return processo, jetons


def test_jeton_nao_pago_e_desvinculado_e_o_processo_segue(builder, gestor_jetons):
    processo, (cancelado, mantido) = _processo_verbas(builder, "500.00", "300.00")

    resposta = _cancelar(gestor_jetons, cancelado)

    assert resposta.status_code == 302
    cancelado.refresh_from_db()
    processo.refresh_from_db()
    assert cancelado.status.status_choice == ProcessoStatus.CANCELADO_ANULADO
    assert cancelado.processo_id is None
    assert status_de(processo) == ProcessoStatus.A_PAGAR_PENDENTE_AUTORIZACAO
    assert processo.valor_bruto == processo.valor_liquido == Decimal("300.00")
    mantido.refresh_from_db()
    assert mantido.processo_id == processo.pk
    assert CancelamentoProcessual.objects.get(jeton=cancelado).processo_id == processo.pk


def test_cancelar_o_ultimo_jeton_cancela_o_processo_vazio(builder, gestor_jetons):
    processo, (jeton,) = _processo_verbas(builder, "500.00")
    _cancelar(gestor_jetons, jeton)
    assert status_de(processo) == ProcessoStatus.CANCELADO_ANULADO


@pytest.mark.parametrize("status_processo", [ProcessoStatus.A_PAGAR_AUTORIZADO, ProcessoStatus.LANCADO_AGUARDANDO_COMPROVANTE])
def test_jeton_em_processo_autorizado_nao_pago_nao_pode_ser_cancelado(builder, gestor_jetons, status_processo):
    processo, (jeton,) = _processo_verbas(builder, "500.00", status=status_processo)

    resposta = _cancelar(gestor_jetons, jeton)

    assert resposta.status_code == 302
    jeton.refresh_from_db()
    assert jeton.processo_id == processo.pk
    assert jeton.status.status_choice == "REVISADA"
    assert status_de(processo) == status_processo
    assert not CancelamentoProcessual.objects.filter(jeton=jeton).exists()


def test_jeton_rejeitado_nao_pode_ser_cancelado(builder, gestor_jetons):
    jeton = _novo_jeton(builder, status="REJEITADA")
    _cancelar(gestor_jetons, jeton)
    jeton.refresh_from_db()
    assert jeton.status.status_choice == "REJEITADA"
    assert not CancelamentoProcessual.objects.filter(jeton=jeton).exists()


def test_verba_cancelada_apos_pagamento_nao_volta_a_paga(jeton_pago, gestor_jetons):
    from apps.verbas_indenizatorias.services.processo_integration import (
        sincronizar_relacoes_apos_transicao,
    )

    _cancelar(gestor_jetons, jeton_pago, valor_devolvido="500,00", data_devolucao="2026-04-10",
              motivo_devolucao="Sessão cancelada", comprovante_devolucao=pdf_upload("gru.pdf"))
    sincronizar_relacoes_apos_transicao(jeton_pago.processo, "PAGO - EM CONFERÊNCIA", "PAGO - CONFERIDO")
    jeton_pago.refresh_from_db()
    assert jeton_pago.status.status_choice == ProcessoStatus.CANCELADO_ANULADO


def test_hub_do_processo_mostra_jeton_cancelado(builder, gestor_jetons, persona_factory):
    processo, (cancelado, _) = _processo_verbas(builder, "500.00", "300.00")
    _cancelar(gestor_jetons, cancelado)
    operador = persona_factory("operador_verbas", perms=[
        "verbas_indenizatorias.pode_gerenciar_processos_verbas", "pagamentos.operador_contas_a_pagar",
    ])

    html = operador.get(reverse("verbas_indenizatorias:processo_verbas_detail", args=[processo.pk])).content.decode()

    assert f"Jeton #{cancelado.pk}" in html
    assert "Cancelada antes do pagamento - desvinculada do processo" in html
