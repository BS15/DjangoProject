"""Testes dos utilitários de filtro compartilhados (commons/shared/filters.py)."""

import django_filters
import pytest

from apps.cadastros.models import Credor
from apps.pagamentos.domain_models import DocumentoProcesso
from commons.shared.filters import (
    BaseStyledFilterSet,
    boolean_filter,
    date_range_filter,
    exact_text_filter,
    icontains_filter,
    month_filter,
    year_filter,
)


def test_date_range_filter_usa_input_date_nativo():
    filtro = date_range_filter(label="Período")

    assert isinstance(filtro, django_filters.DateFromToRangeFilter)
    assert filtro.label == "Período"
    assert filtro.extra["widget"].attrs["type"] == "date"


def test_date_range_filter_repassa_method():
    assert date_range_filter(label="x", method="filtrar").method == "filtrar"


@pytest.mark.parametrize(
    "fabrica, lookup",
    [(month_filter, "month"), (year_filter, "year")],
)
def test_filtros_de_mes_e_ano(fabrica, lookup):
    filtro = fabrica("data_emissao")

    assert isinstance(filtro, django_filters.NumberFilter)
    assert filtro.field_name == "data_emissao"
    assert filtro.lookup_expr == lookup


def test_filtros_de_mes_e_ano_tem_rotulo_padrao():
    assert month_filter("d").label == "Mês"
    assert year_filter("d").label == "Ano"


@pytest.mark.parametrize(
    "fabrica, lookup",
    [(icontains_filter, "icontains"), (exact_text_filter, "exact")],
)
def test_filtros_textuais(fabrica, lookup):
    filtro = fabrica(field_name="nome", label="Nome")

    assert isinstance(filtro, django_filters.CharFilter)
    assert (filtro.field_name, filtro.lookup_expr, filtro.label) == ("nome", lookup, "Nome")


def test_boolean_filter_usa_widget_textual():
    filtro = boolean_filter(label="Ativo?")

    assert isinstance(filtro, django_filters.BooleanFilter)
    assert isinstance(filtro.extra["widget"], django_filters.widgets.BooleanWidget)


class _CredorFilter(BaseStyledFilterSet):
    nome = icontains_filter(label="Nome")

    class Meta:
        model = Credor
        fields = ["tipo"]


class _DocumentoFilter(BaseStyledFilterSet):
    class Meta:
        model = DocumentoProcesso
        fields = ["arquivo"]


def test_base_aplica_classe_bootstrap_em_todos_os_campos():
    filtro = _CredorFilter({}, queryset=Credor.objects.none())

    for campo in filtro.form.fields.values():
        assert campo.widget.attrs["class"] == "form-control form-control-sm"


def test_base_converte_filefield_em_filtro_textual():
    """django-filters não gera filtro para FileField; a base o troca por CharFilter."""
    filtro = _DocumentoFilter.base_filters["arquivo"]

    assert isinstance(filtro, django_filters.CharFilter)


@pytest.mark.django_db
def test_base_filtra_por_texto_parcial_sem_diferenciar_caixa():
    alvo = Credor.objects.create(nome="Maria Souza", cpf_cnpj="52998224725", tipo="PF")
    Credor.objects.create(nome="João Lima", cpf_cnpj="11144477735", tipo="PF")

    filtro = _CredorFilter({"nome": "SOUZA"}, queryset=Credor.objects.all())

    assert list(filtro.qs) == [alvo]
