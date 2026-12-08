"""Filtros da lista de valores a receber."""

import django_filters

from apps.valores_receber import fluxo
from apps.valores_receber.models import ValorAReceber
from commons.shared.filters import BaseStyledFilterSet


class ValorAReceberFilter(BaseStyledFilterSet):
    estado = django_filters.ChoiceFilter(label="Situação", choices=lambda: fluxo.escolhas_de_estado(fluxo.VALOR_A_RECEBER))
    em_aberto = django_filters.BooleanFilter(label="Só em aberto", method="filtrar_em_aberto",
                                             widget=django_filters.widgets.BooleanWidget())
    natureza = django_filters.ChoiceFilter(choices=ValorAReceber.NATUREZA_CHOICES)
    tipo_devedor = django_filters.ChoiceFilter(label="Quem devolve", choices=ValorAReceber.TIPO_DEVEDOR_CHOICES)
    motivo = django_filters.ChoiceFilter(choices=ValorAReceber.MOTIVO_CHOICES)
    devedor__nome = django_filters.CharFilter(label="Devedor", lookup_expr="icontains")
    processo_origem__id = django_filters.NumberFilter(label="Nº do processo")

    class Meta:
        model = ValorAReceber
        fields = ["estado", "em_aberto", "natureza", "tipo_devedor", "motivo", "devedor__nome", "processo_origem__id"]

    def filtrar_em_aberto(self, queryset, name, value):
        estados = fluxo.estados_com_etiqueta(fluxo.VALOR_A_RECEBER, fluxo.EM_ABERTO)
        if value is True:
            return queryset.filter(estado__in=estados)
        if value is False:
            return queryset.exclude(estado__in=estados)
        return queryset
