"""Filtros da caixa de entrada de demandas."""

import django_filters

from apps.demandas import fluxo
from apps.demandas.models import Demanda
from commons.shared.filters import BaseStyledFilterSet


class DemandaFilter(BaseStyledFilterSet):
    estado = django_filters.ChoiceFilter(label="Situação", choices=lambda: fluxo.escolhas_de_estado(fluxo.DEMANDA_ENTRADA))
    origem = django_filters.ChoiceFilter(choices=Demanda.ORIGEM_CHOICES)
    assunto = django_filters.CharFilter(label="Assunto", lookup_expr="icontains")
    remetente_nome = django_filters.CharFilter(label="Remetente", lookup_expr="icontains")
    credor__nome = django_filters.CharFilter(label="Credor", lookup_expr="icontains")

    class Meta:
        model = Demanda
        fields = ["estado", "origem", "assunto", "remetente_nome", "credor__nome"]
