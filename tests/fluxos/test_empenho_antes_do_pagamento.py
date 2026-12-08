"""Regra: despesa sem prévio empenho é vedada (Lei 4.320/1964, art. 60): data do empenho <= pagamento.

Guarda ``empenho_ate_o_pagamento`` nas transições ``lancar`` (hoje) e ``registrar_comprovante`` (data do
comprovante). Empenho emitido depois da nota/serviço (prática do setor, data do SISCAC ainda anterior ao
pagamento) é aceito sem aviso.
"""

from datetime import date, timedelta

from django.urls import reverse
from django.utils import timezone

from apps.pagamentos.domain_models import DocumentoOrcamentario, EstadoProcesso
from tests.conftest import status_de
from tests.fluxos.test_pagamento_apos_vencimento import _mensagens, _vencer, _vincular


def _empenhar_em(processo, data):
    DocumentoOrcamentario.objects.filter(processo=processo).update(data_empenho=data)
    processo.refresh_from_db()


def test_lancamento_barrado_com_empenho_de_data_futura(builder, personas):
    processo = builder.em_status(EstadoProcesso.A_PAGAR_AUTORIZADO)
    _empenhar_em(processo, timezone.localdate() + timedelta(days=1))

    resposta = personas["operador"].post(
        reverse("pagamentos:marcar_como_lancado_action"), {"processo_id": processo.pk}, follow=True
    )

    assert status_de(processo) == EstadoProcesso.A_PAGAR_AUTORIZADO
    assert "posterior ao pagamento" in _mensagens(resposta)


def test_lancamento_com_empenho_de_hoje_e_permitido(builder, personas):
    processo = builder.em_status(EstadoProcesso.A_PAGAR_AUTORIZADO)
    _empenhar_em(processo, timezone.localdate())

    personas["operador"].post(reverse("pagamentos:marcar_como_lancado_action"), {"processo_id": processo.pk})

    assert status_de(processo) == EstadoProcesso.LANCADO_AGUARDANDO_COMPROVANTE


def test_comprovante_anterior_ao_empenho_e_recusado(builder, personas):
    processo = builder.em_status(EstadoProcesso.LANCADO_AGUARDANDO_COMPROVANTE, com_lastro=False)
    builder.documento_orcamentario(processo)
    _vencer(processo, date(2026, 3, 31))
    _empenhar_em(processo, date(2026, 2, 15))

    corpo = _vincular(processo, personas["operador"].user, "2026-02-10")

    assert corpo["sucesso"] is False
    assert status_de(processo) == EstadoProcesso.LANCADO_AGUARDANDO_COMPROVANTE


def test_empenho_posterior_a_nota_mas_anterior_ao_pagamento_e_aceito(builder, personas):
    """Empenho "retroativo": emitido depois da nota/serviço, mas antes do pagamento. Passa sem bloqueio."""
    processo = builder.em_status(EstadoProcesso.LANCADO_AGUARDANDO_COMPROVANTE, com_lastro=False)
    builder.documento_orcamentario(processo)
    builder.nota_fiscal(processo)
    _vencer(processo, date(2026, 3, 31))
    _empenhar_em(processo, date(2026, 2, 15))

    corpo = _vincular(processo, personas["operador"].user, "2026-02-20")

    assert corpo["sucesso"] is True
    assert status_de(processo) == EstadoProcesso.PAGO_EM_CONFERENCIA
