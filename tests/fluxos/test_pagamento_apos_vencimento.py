"""Regra de negócio: pagamento em atraso é vedado (data de pagamento <= vencimento).

Guarda ``pagamento_ate_o_vencimento`` (apps/pagamentos/workflow_regras.py) nas transições
``lancar`` (data = hoje) e ``registrar_comprovante`` (data do comprovante). Conta que chega
vencida: o setor pede a reemissão com novo vencimento e atualiza o processo.
"""

import json
from datetime import date, timedelta

from django.contrib.messages import get_messages
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.test import RequestFactory
from django.urls import reverse
from django.utils import timezone

from apps.pagamentos.domain_models import EstadoProcesso, Processo
from tests.conftest import avancar, pdf_bytes, status_de


def _vencer(processo, vencimento):
    Processo.objects.filter(pk=processo.pk).update(data_vencimento=vencimento)
    processo.refresh_from_db()


def _mensagens(resposta):
    return " ".join(str(m) for m in get_messages(resposta.wsgi_request))


def test_lancamento_bloqueado_quando_hoje_passa_do_vencimento(builder, personas):
    processo = builder.em_status(EstadoProcesso.A_PAGAR_AUTORIZADO)
    _vencer(processo, timezone.localdate() - timedelta(days=1))

    resposta = personas["operador"].post(
        reverse("pagamentos:marcar_como_lancado_action"), {"processo_id": processo.pk}, follow=True
    )

    assert resposta.status_code == 200
    assert status_de(processo) == EstadoProcesso.A_PAGAR_AUTORIZADO
    assert "Pagamento em atraso não é permitido" in _mensagens(resposta)


def test_lancamento_no_dia_do_vencimento_e_permitido(builder, personas):
    processo = builder.em_status(EstadoProcesso.A_PAGAR_AUTORIZADO)
    _vencer(processo, timezone.localdate())

    personas["operador"].post(reverse("pagamentos:marcar_como_lancado_action"), {"processo_id": processo.pk})

    assert status_de(processo) == EstadoProcesso.LANCADO_AGUARDANDO_COMPROVANTE


def _vincular(processo, usuario, data_pagamento):
    from apps.pagamentos.views.payment.comprovantes.actions import (
        vincular_comprovantes_action,
    )

    temp = default_storage.save("temp/temp_comprovante_venc.pdf", ContentFile(pdf_bytes()))
    corpo = {
        "processo_id": processo.pk,
        "comprovantes": [
            {"temp_path": temp, "valor_pago": str(processo.valor_liquido), "data_pagamento": data_pagamento,
             "credor_nome": processo.credor.nome, "numero_comprovante": "456"}
        ],
    }
    request = RequestFactory().post("/x", data=json.dumps(corpo), content_type="application/json")
    request.user = usuario
    return json.loads(vincular_comprovantes_action(request).content)


def test_comprovante_com_data_posterior_ao_vencimento_e_recusado(builder, personas):
    processo = builder.em_status(EstadoProcesso.LANCADO_AGUARDANDO_COMPROVANTE, com_lastro=False)
    builder.documento_orcamentario(processo)
    _vencer(processo, date(2026, 2, 10))

    corpo = _vincular(processo, personas["operador"].user, "2026-02-20")

    assert corpo["sucesso"] is False
    assert "Pagamento em atraso não é permitido" in json.dumps(corpo, ensure_ascii=False)
    assert status_de(processo) == EstadoProcesso.LANCADO_AGUARDANDO_COMPROVANTE


def test_comprovante_ate_o_vencimento_e_aceito(builder, personas):
    processo = builder.em_status(EstadoProcesso.LANCADO_AGUARDANDO_COMPROVANTE, com_lastro=False)
    builder.documento_orcamentario(processo)
    _vencer(processo, date(2026, 2, 20))

    corpo = _vincular(processo, personas["operador"].user, "2026-02-20")

    assert corpo["sucesso"] is True
    assert status_de(processo) == EstadoProcesso.PAGO_EM_CONFERENCIA


def test_pauta_nao_quebra_com_processo_invalido_e_inclui_os_demais(builder, personas):
    """Antes: ValidationError do full_clean virava erro 500 e barrava o lote inteiro."""
    conselheiro = personas["conselheiro"]
    reuniao = builder.reuniao(numero=31)
    bom = builder.em_status(EstadoProcesso.PAGO_A_CONTABILIZAR)
    avancar(bom, EstadoProcesso.CONTABILIZADO_CONSELHO, personas["contador"].user)
    ruim = builder.em_status(EstadoProcesso.PAGO_A_CONTABILIZAR)
    avancar(ruim, EstadoProcesso.CONTABILIZADO_CONSELHO, personas["contador"].user)
    Processo.objects.filter(pk=ruim.pk).update(data_vencimento=date(2026, 1, 10), data_pagamento=date(2026, 1, 20))

    resposta = conselheiro.post(
        reverse("pagamentos:montar_pauta_reuniao_action", args=[reuniao.pk]),
        {"processos_selecionados": [bom.pk, ruim.pk]},
        follow=True,
    )

    assert resposta.status_code == 200
    bom.refresh_from_db()
    ruim.refresh_from_db()
    assert bom.reuniao_conselho_id == reuniao.pk
    assert ruim.reuniao_conselho_id is None
    assert f"Processo #{ruim.pk}" in _mensagens(resposta)
