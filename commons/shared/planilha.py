"""Exportação segura de planilhas (CSV/XLSX): neutraliza injeção de fórmula."""

import re

_INICIOS_PERIGOSOS = ("=", "+", "-", "@", "\t", "\r")
_NUMERO = re.compile(r"^[+-]?[\d.,\s]+$")


def celula_segura(valor):
    """Prefixa ``'`` em texto que o Excel/LibreOffice interpretaria como fórmula.

    Números, datas e ``None`` passam intactos; texto numérico como ``-12,50`` também.
    """
    if not isinstance(valor, str) or not valor.startswith(_INICIOS_PERIGOSOS):
        return valor
    if valor[0] in "+-" and _NUMERO.match(valor):
        return valor
    return "'" + valor


def linha_segura(valores):
    """Aplica :func:`celula_segura` a cada valor de uma linha."""
    return [celula_segura(v) for v in valores]
