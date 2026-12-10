"""Relatório das retenções agrupadas (PDF anexado ao recolhimento): identifica o prestador e a data
de pagamento que definiu a competência, para a conferência do ordenador e da contadora."""

import datetime as dt
from decimal import Decimal
from io import BytesIO

import pytest
from pypdf import PdfReader

from apps.pagamentos.domain_models import EstadoProcesso
from apps.retencoes.models import CodigosImposto, RetencaoImposto
from apps.retencoes.services.impostos_relatorios import (
    gerar_relatorio_retencoes_agrupamento_pdf,
)

pytestmark = pytest.mark.django_db


def _texto(pdf_bytes):
    return "\n".join(pagina.extract_text() for pagina in PdfReader(BytesIO(pdf_bytes)).pages)


def _retencao(builder, *, beneficiario=None, data_pagamento=None):
    processo = builder.criar(EstadoProcesso.PAGO_EM_CONFERENCIA)
    type(processo).objects.filter(pk=processo.pk).update(data_pagamento=dt.date(2027, 2, 11))
    nota = builder.nota_fiscal(processo, valor=Decimal("1000.00"))
    type(nota).objects.filter(pk=nota.pk).update(nome_emitente=builder.credor(nome="Prestadora Exemplo"))
    nota.refresh_from_db()
    codigo, _ = CodigosImposto.objects.get_or_create(
        codigo="6190", defaults={"aliquota": Decimal("9.45"), "regra_competencia": "pagamento"})
    return RetencaoImposto.objects.create(
        nota_fiscal=nota, beneficiario=beneficiario, codigo=codigo, valor=Decimal("94.50"),
        data_pagamento=data_pagamento, rendimento_tributavel=Decimal("1000.00"))


def test_sem_dados_na_retencao_usa_emitente_e_pagamento_do_processo(builder):
    retencao = _retencao(builder)

    texto = _texto(gerar_relatorio_retencoes_agrupamento_pdf([retencao], 99))

    assert "beneficiario: Prestadora Exemplo" in texto
    assert "data_pagamento: 2027-02-11" in texto


def test_dados_da_propria_retencao_prevalecem(builder):
    retencao = _retencao(builder, beneficiario=builder.credor(nome="Beneficiario Proprio"),
                         data_pagamento=dt.date(2027, 2, 9))

    texto = _texto(gerar_relatorio_retencoes_agrupamento_pdf([retencao], 99))

    assert "beneficiario: Beneficiario Proprio" in texto
    assert "data_pagamento: 2027-02-09" in texto
