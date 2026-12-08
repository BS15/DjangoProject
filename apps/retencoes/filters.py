"""Filtros de listagem para o domínio fiscal (retenções e documentos fiscais)."""

import django_filters

from apps.cadastros.models import Credor
from apps.pagamentos.domain_models import Processo
from apps.retencoes.fluxo import escolhas_de_estado
from apps.retencoes.models import (
    CodigosImposto,
    DocumentoFiscal,
    RetencaoImposto,
)
from commons.shared.filters import (
    BaseStyledFilterSet,
    boolean_filter,
    icontains_filter,
    month_filter,
    year_filter,
)


def _escolhas_estado_retencao():
    """Estados vêm da definição (workflows/retencao_imposto.yaml), não de catálogo no banco."""
    return escolhas_de_estado()


class NumeroInvalidoEsvaziaMixin:
    """Número de processo inválido devolve lista vazia, em vez de ignorar o filtro.

    Por padrão o django-filters descarta campos inválidos e lista tudo; aqui,
    se algum campo de ``campos_numericos_estritos`` foi informado com valor
    inválido, nenhum registro corresponde à busca.
    """

    campos_numericos_estritos: tuple[str, ...] = ()

    def filter_queryset(self, queryset):
        erros = self.form.errors
        if any(campo in erros for campo in self.campos_numericos_estritos):
            return queryset.none()
        return super().filter_queryset(queryset)


class RetencaoNotaFilter(NumeroInvalidoEsvaziaMixin, BaseStyledFilterSet):
    """Filtro de retenções na visão agrupada por documento fiscal."""

    campos_numericos_estritos = ('processo',)

    mes = month_filter('data_emissao', label='Mês da Emissão')
    ano = year_filter('data_emissao', label='Ano da Emissão')
    processo = django_filters.NumberFilter(field_name='processo__id', label='Nº do Processo')
    emitente = icontains_filter(field_name='nome_emitente__nome', label='Emitente/Credor')
    beneficiario = django_filters.ModelChoiceFilter(
        field_name='retencoes__beneficiario',
        queryset=Credor.objects.all(),
        label='Beneficiário'
    )
    imposto = django_filters.ModelChoiceFilter(
        field_name='retencoes__codigo',
        queryset=CodigosImposto.objects.filter(is_active=True),
        label='Tipo de Imposto'
    )
    status = django_filters.ChoiceFilter(
        field_name='retencoes__estado',
        choices=_escolhas_estado_retencao,
        label='Status',
        empty_label='Todos',
    )

    class Meta:
        model = DocumentoFiscal
        fields = ['mes', 'ano', 'processo', 'emitente', 'beneficiario', 'imposto', 'status']


class RetencaoProcessoFilter(NumeroInvalidoEsvaziaMixin, BaseStyledFilterSet):
    """Filtro de retenções na visão agrupada por processo."""

    campos_numericos_estritos = ('processo',)

    mes = month_filter('notas_fiscais__data_emissao', label='Mês da Emissão')
    ano = year_filter('notas_fiscais__data_emissao', label='Ano da Emissão')
    processo = django_filters.NumberFilter(field_name='id', label='Nº do Processo')
    credor = icontains_filter(field_name='credor__nome', label='Credor')
    imposto = django_filters.ModelChoiceFilter(
        field_name='notas_fiscais__retencoes__codigo',
        queryset=CodigosImposto.objects.filter(is_active=True),
        label='Tipo de Imposto'
    )
    status = django_filters.ChoiceFilter(
        field_name='notas_fiscais__retencoes__estado',
        choices=_escolhas_estado_retencao,
        label='Status',
        empty_label='Todos',
    )

    class Meta:
        model = Processo
        fields = ['mes', 'ano', 'processo', 'credor', 'imposto', 'status']


class RetencaoIndividualFilter(NumeroInvalidoEsvaziaMixin, BaseStyledFilterSet):
    """Filtro granular para listagem individual de impostos retidos."""

    campos_numericos_estritos = ('processo_lancamento',)

    mes = month_filter('nota_fiscal__data_emissao', label='Mês (Emissão NF)')
    ano = year_filter('nota_fiscal__data_emissao', label='Ano (Emissão NF)')
    nota_fiscal = icontains_filter(field_name='nota_fiscal__numero_nota_fiscal', label='Nº Documento Fiscal')
    processo_lancamento = django_filters.NumberFilter(
        field_name='nota_fiscal__processo__id', label='Processo de Lançamento'
    )
    emitente = icontains_filter(field_name='nota_fiscal__nome_emitente__nome', label='Emitente/Credor')
    beneficiario = django_filters.ModelChoiceFilter(
        field_name='beneficiario',
        queryset=Credor.objects.all(),
        label='Beneficiário'
    )
    imposto = django_filters.ModelChoiceFilter(
        field_name='codigo',
        queryset=CodigosImposto.objects.filter(is_active=True),
        label='Tipo de Imposto'
    )
    status = django_filters.ChoiceFilter(
        field_name='estado',
        choices=_escolhas_estado_retencao,
        label='Status',
        empty_label='Todos',
    )

    class Meta:
        model = RetencaoImposto
        fields = ['mes', 'ano', 'nota_fiscal', 'processo_lancamento', 'emitente', 'beneficiario', 'imposto', 'status']


class DocumentoFiscalFilter(BaseStyledFilterSet):
    """Filtro para documentos fiscais por número, emitente e ateste."""

    numero_nota_fiscal = icontains_filter(label='Nº da Nota')
    nome_emitente__nome = icontains_filter(label='Nome do Emitente')
    atestada = boolean_filter(label='Status de Liquidação (Atestada?)')

    class Meta:
        model = DocumentoFiscal
        fields = ['numero_nota_fiscal', 'nome_emitente__nome', 'atestada']
