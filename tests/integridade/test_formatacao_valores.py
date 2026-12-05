"""Formatação de valores do processo: traço enquanto o valor ainda não foi apurado."""

from decimal import Decimal

import pytest

from commons.shared.text_tools import VALOR_PENDENTE, format_brl_currency_pendente


@pytest.mark.parametrize("valor", [None, 0, Decimal(0), Decimal("0.00"), "", "0,00"])
def test_valor_nao_apurado_exibe_traco(valor):
    assert format_brl_currency_pendente(valor) == VALOR_PENDENTE


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [(Decimal("1500.00"), "R$ 1.500,00"), (Decimal("0.01"), "R$ 0,01"), ("1234,5", "R$ 1.234,50")],
)
def test_valor_apurado_exibe_moeda(valor, esperado):
    assert format_brl_currency_pendente(valor) == esperado
