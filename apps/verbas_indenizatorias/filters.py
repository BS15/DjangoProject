"""Filtros de listagem para o domínio de verbas indenizatórias."""

import django_filters

from apps.pagamentos.filters import (
    BaseStyledFilterSet,
    date_range_filter,
    icontains_filter,
)
from apps.verbas_indenizatorias.constants import EstadoVerba
from apps.verbas_indenizatorias.models import (
    AuxilioRepresentacao,
    Diaria,
    Jeton,
    ReembolsoCombustivel,
    Tabela_Valores_Unitarios_Verbas_Indenizatorias,
)


def _filtro_estado():
    return django_filters.ChoiceFilter(choices=EstadoVerba.choices, label='Status')


class DiariaFilter(BaseStyledFilterSet):
    """Filtro para listagem de diárias com critérios operacionais."""

    numero_siscac__icontains = icontains_filter(field_name='numero_siscac', label='Nº SISCAC')
    data_saida = date_range_filter(label='Data Saída (De - Até)')
    cidade_destino__icontains = icontains_filter(field_name='cidade_destino', label='Destino')

    estado = _filtro_estado()

    class Meta:
        model = Diaria
        fields = ['beneficiario', 'estado']


class ReembolsoFilter(BaseStyledFilterSet):
    """Filtro para reembolsos de combustível."""

    numero_sequencial__icontains = icontains_filter(field_name='numero_sequencial', label='Nº Seq.')

    estado = _filtro_estado()

    class Meta:
        model = ReembolsoCombustivel
        fields = ['beneficiario', 'estado']


class JetonFilter(BaseStyledFilterSet):
    """Filtro para lançamentos de jeton."""

    numero_sequencial__icontains = icontains_filter(field_name='numero_sequencial', label='Nº Seq.')
    reuniao__icontains = icontains_filter(field_name='reuniao', label='Reunião')

    estado = _filtro_estado()

    class Meta:
        model = Jeton
        fields = ['beneficiario', 'estado']


class AuxilioFilter(BaseStyledFilterSet):
    """Filtro para auxílios de representação."""

    numero_sequencial__icontains = icontains_filter(field_name='numero_sequencial', label='Nº Seq.')

    estado = _filtro_estado()

    class Meta:
        model = AuxilioRepresentacao
        fields = ['beneficiario', 'estado']


class TabelaValoresUnitariosFilter(BaseStyledFilterSet):
    """Filtro para tabela de valores unitários de verbas."""

    class Meta:
        model = Tabela_Valores_Unitarios_Verbas_Indenizatorias
        fields = '__all__'

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        rotulos = {'tipo': 'Tipo de Verba', 'cargo_funcao': 'Cargo/Função', 'valor_unitario': 'Valor Unitário'}
        for nome, rotulo in rotulos.items():
            if nome in self.form.fields:
                self.form.fields[nome].label = rotulo
