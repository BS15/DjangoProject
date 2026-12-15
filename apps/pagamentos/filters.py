"""Filtros de listagem para o domínio de fluxo financeiro e documental.

Este módulo define filtros para pesquisa e listagem de processos, documentos e pagamentos no fluxo financeiro.
"""

import django_filters

from apps.pagamentos import fluxo
from apps.pagamentos.models import (
    Contingencia,
    Pendencia,
    Processo,
    TiposDePagamento,
)
from commons.shared.filters import (
    BaseStyledFilterSet,
    date_range_filter,
    icontains_filter,
)


class ProcessoFilter(BaseStyledFilterSet):
    """Filtro completo para listagem de processos de pagamento."""

    credor_nome = icontains_filter(field_name='credor__nome', label='Credor (Nome)')
    n_nota_empenho = django_filters.CharFilter(method='filter_n_nota_empenho', label='Nº Empenho')
    ano_exercicio = django_filters.NumberFilter(method='filter_ano_exercicio', label='Ano Exercício')

    data_empenho = date_range_filter(method='filter_data_empenho', label='Data Empenho (De - Até)')
    data_vencimento = date_range_filter(label='Data Vencimento (De - Até)')
    data_pagamento = date_range_filter(label='Data Pagamento (De - Até)')

    valor_bruto = django_filters.RangeFilter(label='Valor Bruto (Min - Max)')
    valor_liquido = django_filters.RangeFilter(label='Valor Líquido (Min - Max)')
    # Estados da definição carregada (todas as versões), não do enum do fluxo padrão.
    estado = django_filters.ChoiceFilter(choices=fluxo.escolhas_de_estado, label='Status')

    class Meta:
        model = Processo
        fields = '__all__'
        exclude = ['workflow_versao']

    def filter_n_nota_empenho(self, queryset, name, value):
        return queryset.filter(documentos_orcamentarios__numero_nota_empenho__icontains=value).distinct()

    def filter_ano_exercicio(self, queryset, name, value):
        return queryset.filter(documentos_orcamentarios__ano_exercicio=value).distinct()

    def filter_data_empenho(self, queryset, name, value):
        if not value:
            return queryset
        if value.start:
            queryset = queryset.filter(documentos_orcamentarios__data_empenho__gte=value.start)
        if value.stop:
            queryset = queryset.filter(documentos_orcamentarios__data_empenho__lte=value.stop)
        return queryset.distinct()


def _escolhas_estado_pendencia():
    from apps.pagamentos.pendencias import escolhas_de_estado

    return escolhas_de_estado()


class PendenciaFilter(BaseStyledFilterSet):
    """Filtro de pendências por processo, credor e classificação."""

    processo__id = django_filters.NumberFilter(label="ID do Processo")
    processo__credor__nome = icontains_filter(label="Credor")
    estado = django_filters.ChoiceFilter(label="Situação", choices=_escolhas_estado_pendencia)

    class Meta:
        model = Pendencia
        fields = ['tipo', 'estado']


def _escolhas_estado_contingencia():
    from apps.pagamentos.contingencias import escolhas_de_estado

    return escolhas_de_estado()


class ContingenciaFilter(BaseStyledFilterSet):
    """Filtro para acompanhamento de solicitações de contingência."""

    processo__id = django_filters.NumberFilter(label="Nº do Processo")
    solicitante__username = icontains_filter(label="Solicitante")
    estado = django_filters.ChoiceFilter(choices=_escolhas_estado_contingencia, label="Situação",
                                         empty_label="Todas")

    class Meta:
        model = Contingencia
        fields = []

    # O campo é DateTimeField: compara só a data (o filtro automático exigia hora exata).
    data_solicitacao = django_filters.DateFilter(
        lookup_expr='date', label="Data da Solicitação",
        widget=django_filters.widgets.forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
    )


class ArquivamentoFilter(BaseStyledFilterSet):
    """Filtro enxuto do arquivo morto/digital com critérios operacionais."""

    credor_nome = icontains_filter(field_name='credor__nome', label='Credor (Nome)')
    n_nota_empenho = django_filters.CharFilter(method='filter_n_nota_empenho', label='Nº Empenho')
    data_pagamento = date_range_filter(label='Data Pagamento (De - Até)')
    valor_liquido = django_filters.RangeFilter(label='Valor Líquido (Min - Max)')

    class Meta:
        model = Processo
        fields = []

    def filter_n_nota_empenho(self, queryset, name, value):
        return queryset.filter(documentos_orcamentarios__numero_nota_empenho__icontains=value).distinct()


class AEmpenharFilter(ProcessoFilter):
    """Filtro enxuto da fila `A EMPENHAR`, reaproveitando `ProcessoFilter`."""

    tipo_pagamento = django_filters.ModelChoiceFilter(
        queryset=TiposDePagamento.objects.filter(ativo=True),
        label='Tipo de Pagamento',
        empty_label='Todos',
    )

    # A fila só tem processos em A EMPENHAR, ainda sem documento orçamentário nem
    # pagamento: estes filtros herdados nunca mudariam o resultado.
    n_nota_empenho = None
    ano_exercicio = None
    data_empenho = None
    data_pagamento = None
    estado = None

    class Meta(ProcessoFilter.Meta):
        # Evita herdar filtros automáticos de todos os campos do modelo (incluindo
        # campos não aderentes à fila, como arquivos) e mantém apenas filtros
        # explicitamente declarados no filtro-base + desta especialização.
        fields = []

