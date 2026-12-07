"""``<input type="date">`` só aceita valor ISO (``2026-12-07``).

Com ``LANGUAGE_CODE = 'pt-br'``, um ``DateInput`` sem ``format`` renderiza ``07/12/2026``: o navegador
descarta o valor e o campo aparece vazio — no cadastro (data padrão perdida) e, pior, na edição
(data já gravada some e o campo obrigatório bloqueia o envio). Regressão de BUG-061.
"""

import importlib
import inspect

import pytest
from django import forms

pytestmark = pytest.mark.integridade

MODULOS_DE_FORMULARIOS = [
    "apps.cadastros.forms",
    "apps.pagamentos.forms",
    "apps.retencoes.forms",
    "apps.suprimentos.forms",
    "apps.verbas_indenizatorias.forms",
]


def _formularios():
    for nome_modulo in MODULOS_DE_FORMULARIOS:
        modulo = importlib.import_module(nome_modulo)
        for nome, classe in inspect.getmembers(modulo, inspect.isclass):
            if issubclass(classe, forms.BaseForm) and classe.__module__ == nome_modulo:
                yield pytest.param(classe, id=f"{nome_modulo.split('.')[1]}.{nome}")


@pytest.mark.django_db
@pytest.mark.parametrize("classe", list(_formularios()))
def test_campos_type_date_renderizam_em_iso(classe):
    try:
        campos = classe.base_fields
    except AttributeError:  # pragma: no cover
        return
    errados = [
        nome
        for nome, campo in campos.items()
        if isinstance(campo.widget, forms.DateInput)
        and campo.widget.input_type == "date"
        and campo.widget.format != "%Y-%m-%d"
    ]
    assert not errados, f"{classe.__name__}: DateInput(type=date) sem format='%Y-%m-%d' em {errados}"
