"""Filtros de listagem para o domínio de suprimentos de fundos."""

import django_filters

from apps.pagamentos.filters import (
    BaseStyledFilterSet,
    date_range_filter,
    icontains_filter,
)
from apps.suprimentos.fluxo import SUPRIMENTO_FUNDOS, escolhas_de_estado
from apps.suprimentos.models import PrestacaoContasSuprimento, SuprimentoDeFundos


def _escolhas_suprimento():
    return escolhas_de_estado(SUPRIMENTO_FUNDOS)


class SuprimentoPainelFilter(BaseStyledFilterSet):
    """Filtro operacional do painel de suprimentos."""

    suprido = icontains_filter(field_name="suprido__nome", label="Suprido(a)")
    lotacao = icontains_filter(field_name="lotacao", label="Lotação")
    inicio_periodo = date_range_filter(label="Início Período (De - Até)")
    # Estados vêm da definição (workflows/suprimento_fundos.yaml), não de catálogo no banco.
    estado = django_filters.ChoiceFilter(
        field_name="estado",
        choices=_escolhas_suprimento,
        label="Status",
        empty_label="Todos",
    )

    class Meta:
        model = SuprimentoDeFundos
        fields = []


class PrestacaoSuprimentoReviewFilter(BaseStyledFilterSet):
    """Filtro operacional da fila de revisão de prestações de suprimento."""

    suprido = icontains_filter(field_name="suprimento__suprido__nome", label="Suprido(a)")
    lotacao = icontains_filter(field_name="suprimento__lotacao", label="Lotação")
    submetido_por = icontains_filter(field_name="submetido_por__username", label="Enviado por")
    submetido_em = date_range_filter(label="Enviada em (De - Até)")

    class Meta:
        model = PrestacaoContasSuprimento
        fields = []
