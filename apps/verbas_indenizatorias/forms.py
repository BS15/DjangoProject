"""Formulários de entrada para verbas indenizatórias.

Este módulo define formulários para cadastro, edição e validação de diárias, reembolsos, jetons e auxílios.
"""

from django import forms
from django.forms import inlineformset_factory

from apps.verbas_indenizatorias.models import (
    _CAMPOS_PERMITIDOS_CONTINGENCIA_DIARIA,
    AuxilioRepresentacao,
    Diaria,
    DocumentoComprovacao,
    Jeton,
    PrestacaoContasDiaria,
    ReembolsoCombustivel,
    Tabela_Valores_Unitarios_Verbas_Indenizatorias,
    TrechoReembolso,
    url_rota_google_maps,
)


def usuarios_proponentes():
    """Usuários ativos que podem autorizar diárias (permissão direta, por grupo ou superusuário)."""
    from django.contrib.auth.models import Permission, User
    from django.db.models import Q

    perm = Permission.objects.filter(
        content_type__app_label="verbas_indenizatorias", codename="pode_autorizar_diarias"
    ).first()
    filtro = Q(is_superuser=True)
    if perm:
        filtro |= Q(user_permissions=perm) | Q(groups__permissions=perm)
    return User.objects.filter(filtro, is_active=True).distinct().order_by("first_name", "username")


class DiariaForm(forms.ModelForm):
    """Formulário de diárias com valor total calculável no servidor.

    O valor total vem da tabela de valores unitários (``Diaria.save``). Valor digitado só é aceito
    quando ``valor_manual_permitido`` (entrada do backoffice); na solicitação aberta a qualquer
    funcionário o campo é ignorado.
    """

    valor_manual_permitido = False

    class Meta:
        model = Diaria
        fields = ['data_solicitacao', 'beneficiario', 'proponente', 'tipo_solicitacao', 'diaria_inicial', 'data_saida', 'data_retorno', 'cidade_origem', 'cidade_destino', 'fora_da_jurisdicao', 'objetivo', 'meio_de_transporte', 'quantidade_diarias', 'valor_total']
        widgets = {
            'fora_da_jurisdicao': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'data_solicitacao': forms.DateInput(format='%Y-%m-%d', attrs={'class': 'form-control', 'type': 'date'}),
            'beneficiario': forms.Select(attrs={'class': 'form-select'}),
            'proponente': forms.Select(attrs={'class': 'form-select'}),
            'tipo_solicitacao': forms.Select(attrs={'class': 'form-select'}),
            'diaria_inicial': forms.Select(attrs={'class': 'form-select'}),
            'data_saida': forms.DateInput(format='%Y-%m-%d', attrs={'class': 'form-control', 'type': 'date'}),
            'data_retorno': forms.DateInput(format='%Y-%m-%d', attrs={'class': 'form-control', 'type': 'date'}),
            'cidade_origem': forms.TextInput(attrs={'class': 'form-control'}),
            'cidade_destino': forms.TextInput(attrs={'class': 'form-control'}),
            'objetivo': forms.Textarea(attrs={'class': 'form-control', 'rows': 4}),
            'meio_de_transporte': forms.Select(attrs={'class': 'form-select'}),
            'quantidade_diarias': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.5', 'readonly': 'readonly'}),
            'valor_total': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'readonly': 'readonly', 'id': 'id_valor_total'}),
        }

    def __init__(self, *args, valor_manual_permitido=None, **kwargs):
        super().__init__(*args, **kwargs)
        if valor_manual_permitido is not None:
            self.valor_manual_permitido = valor_manual_permitido
        # Diária é paga a pessoa física: pessoas jurídicas não aparecem como beneficiário.
        self.fields['beneficiario'].queryset = self.fields['beneficiario'].queryset.filter(tipo='PF')
        self.fields['diaria_inicial'].required = False
        self.fields['diaria_inicial'].queryset = Diaria.objects.none()
        self.fields['diaria_inicial'].help_text = 'Obrigatório apenas para complementação.'
        self.fields['proponente'].queryset = usuarios_proponentes()
        self.fields['proponente'].help_text = 'Quem autoriza a diária (usuários com permissão de autorizar diárias).'

        beneficiario_id = None
        if self.is_bound:
            beneficiario_id = self.data.get('beneficiario')
        elif self.instance and self.instance.beneficiario_id:
            beneficiario_id = self.instance.beneficiario_id

        if beneficiario_id:
            try:
                beneficiario_id = int(beneficiario_id)
                qs = Diaria.objects.filter(
                    beneficiario_id=beneficiario_id,
                    tipo_solicitacao='INICIAL',
                ).order_by('-data_solicitacao', '-id')
                if self.instance and self.instance.pk:
                    qs = qs.exclude(pk=self.instance.pk)
                self.fields['diaria_inicial'].queryset = qs
            except (TypeError, ValueError):
                self.fields['diaria_inicial'].queryset = Diaria.objects.none()

    def clean(self):
        """Permite valor total vazio para cenários de cálculo automático posterior."""
        cleaned_data = super().clean()
        if not self.valor_manual_permitido or not cleaned_data.get('valor_total'):
            cleaned_data['valor_total'] = None
        from apps.verbas_indenizatorias.workflow_regras import (
            proponente_e_o_beneficiario,
        )

        proponente = cleaned_data.get('proponente')
        if proponente and proponente_e_o_beneficiario(proponente.pk, cleaned_data.get('beneficiario')):
            self.add_error('proponente', 'O proponente não pode ser o próprio beneficiário: indique outra pessoa.')
        return cleaned_data


class DiariaComSolicitacaoAssinadaForm(DiariaForm):
    """Entrada alternativa de diária com solicitação já assinada anexada pelo operador."""

    valor_manual_permitido = True

    solicitacao_assinada_arquivo = forms.FileField(
        label="Solicitação assinada (PDF)",
        required=True,
        widget=forms.ClearableFileInput(attrs={'class': 'form-control', 'accept': '.pdf'}),
        help_text='Anexe o PDF da solicitação já assinada para cadastro direto da diária.',
    )

    def clean_solicitacao_assinada_arquivo(self):
        arquivo = self.cleaned_data.get('solicitacao_assinada_arquivo')
        if not arquivo:
            raise forms.ValidationError('Anexe a solicitação assinada.')

        nome = (arquivo.name or '').lower()
        if not nome.endswith('.pdf'):
            raise forms.ValidationError('A solicitação assinada deve ser enviada em PDF.')
        return arquivo


class _DiariaReembolsoChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        periodo = f"{obj.data_saida:%d/%m/%Y} a {obj.data_retorno:%d/%m/%Y}"
        numero = f"SISCAC {obj.numero_siscac}" if obj.numero_siscac else f"#{obj.pk}"
        return f"Diária {numero} – {obj.beneficiario.nome} – {obj.cidade_origem} → {obj.cidade_destino} ({periodo})"


def diarias_elegiveis_para_reembolso():
    """Diárias com veículo próprio, ainda não pagas nem encerradas, sem reembolso ativo."""
    from django.db.models import Exists, OuterRef

    from apps.verbas_indenizatorias.models import (
        _ESTADOS_DIARIA_ACEITAM_REEMBOLSO,
        ESTADOS_REEMBOLSO_INATIVOS,
    )

    com_reembolso = ReembolsoCombustivel.objects.filter(diaria=OuterRef("pk")).exclude(
        estado__in=ESTADOS_REEMBOLSO_INATIVOS
    )
    return (
        Diaria.objects.select_related("beneficiario")
        .filter(estado__in=_ESTADOS_DIARIA_ACEITAM_REEMBOLSO)
        .filter(meio_de_transporte__gera_reembolso_combustivel=True)
        .exclude(Exists(com_reembolso))
        .order_by("-data_saida", "-id")
    )


class TrechoReembolsoForm(forms.ModelForm):
    class Meta:
        model = TrechoReembolso
        fields = ['ordem', 'origem', 'destino', 'data']
        widgets = {
            'ordem': forms.NumberInput(attrs={'class': 'form-control form-control-sm', 'min': 1, 'style': 'width:5em'}),
            'origem': forms.TextInput(attrs={'class': 'form-control form-control-sm'}),
            'destino': forms.TextInput(attrs={'class': 'form-control form-control-sm'}),
            'data': forms.DateInput(format='%Y-%m-%d', attrs={'class': 'form-control form-control-sm', 'type': 'date'}),
        }


class _TrechosBaseFormSet(forms.BaseInlineFormSet):
    """Ao menos um trecho, todos dentro do período da diária (``periodo`` = (saída, retorno))."""

    def __init__(self, *args, periodo=None, **kwargs):
        self.periodo = periodo
        super().__init__(*args, **kwargs)

    def clean(self):
        super().clean()
        if any(self.errors):
            return
        validos = [
            f for f in self.forms
            if f.cleaned_data and not f.cleaned_data.get('DELETE', False)
        ]
        if not validos:
            raise forms.ValidationError("Informe ao menos um trecho feito em veículo próprio.")
        if not self.periodo:
            return
        saida, retorno = self.periodo
        for f in validos:
            data = f.cleaned_data.get('data')
            if data and not (saida <= data <= retorno):
                f.add_error('data', f'Fora do período da diária ({saida:%d/%m/%Y} a {retorno:%d/%m/%Y}).')


TrechoReembolsoFormSet = inlineformset_factory(
    ReembolsoCombustivel, TrechoReembolso, form=TrechoReembolsoForm, formset=_TrechosBaseFormSet,
    extra=1, can_delete=True,
)


def trechos_iniciais_da_diaria(diaria):
    """Ida e volta da diária, para pré-preencher a solicitação de reembolso."""
    return [
        {'ordem': 1, 'origem': diaria.cidade_origem, 'destino': diaria.cidade_destino, 'data': diaria.data_saida},
        {'ordem': 2, 'origem': diaria.cidade_destino, 'destino': diaria.cidade_origem, 'data': diaria.data_retorno},
    ]


def formset_novos_trechos(diaria, data=None):
    """Formset da solicitação de reembolso (ainda sem reembolso gravado)."""
    formset_class = inlineformset_factory(
        ReembolsoCombustivel, TrechoReembolso, form=TrechoReembolsoForm, formset=_TrechosBaseFormSet,
        extra=0 if data is not None else 3, can_delete=True,
    )
    if data is not None:
        return formset_class(data, instance=ReembolsoCombustivel(), prefix='trechos',
                             periodo=(diaria.data_saida, diaria.data_retorno))
    iniciais = trechos_iniciais_da_diaria(diaria)
    return formset_class(instance=ReembolsoCombustivel(), prefix='trechos', initial=iniciais,
                         periodo=(diaria.data_saida, diaria.data_retorno))


def _campos_das_regras_da_instalacao(form, settings):
    """Campos que só existem quando a instalação liga a regra correspondente (ex.: CRECI-SC)."""
    if not getattr(settings, 'VERBAS_REEMBOLSO_EXIGE_DESTINO_NAO_LIMITROFE', False):
        del form.fields['destino_nao_limitrofe']


class CalculoReembolsoForm(forms.ModelForm):
    """Preço médio e km, informados pelo contas a pagar; o sistema calcula o valor."""

    class Meta:
        model = ReembolsoCombustivel
        fields = ['preco_combustivel', 'distancia_km', 'destino_nao_limitrofe']
        widgets = {
            'distancia_km': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'min': '0.1'}),
            'preco_combustivel': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.001', 'min': '0.001'}),
            'destino_nao_limitrofe': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }
        help_texts = {
            'distancia_km': (
                'Total de km rodados em veículo próprio (ida e volta), conforme consulta a serviço de '
                'mapas (ex.: Google Maps) com as cidades dos trechos do reembolso. Anexe o print da rota '
                'como documento.'
            ),
        }

    def __init__(self, *args, **kwargs):
        from django.conf import settings

        super().__init__(*args, **kwargs)
        self.fields['preco_combustivel'].required = True
        self.fields['distancia_km'].required = True
        _campos_das_regras_da_instalacao(self, settings)


class ReembolsoForm(forms.ModelForm):
    """Reembolso de combustível de uma diária com veículo próprio.

    O operador informa o preço médio da gasolina no estado para o período e os km rodados; o valor
    (percentual × preço × km) é calculado pelo modelo. Os dados da viagem vêm da diária.
    """

    diaria = _DiariaReembolsoChoiceField(
        queryset=Diaria.objects.none(),
        label="Diária (com veículo próprio)",
        widget=forms.Select(attrs={'class': 'form-select'}),
        help_text="Beneficiário, período e cidades são os da diária.",
    )

    class Meta:
        model = ReembolsoCombustivel
        fields = ['diaria', 'numero_sequencial', 'preco_combustivel', 'distancia_km',
                  'destino_nao_limitrofe', 'objetivo']
        widgets = {
            'numero_sequencial': forms.TextInput(attrs={'class': 'form-control'}),
            'distancia_km': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'min': '0.1'}),
            'preco_combustivel': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.001', 'min': '0.001'}),
            'objetivo': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Em branco: o objetivo da diária'}),
            'destino_nao_limitrofe': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }
        help_texts = {
            'distancia_km': (
                'Total de km rodados em veículo próprio (ida e volta), conforme consulta a serviço de '
                'mapas (ex.: Google Maps). Pode ficar em branco e ser informado depois, no reembolso. '
                'Os trechos começam como ida e volta da diária e podem ser ajustados no reembolso.'
            ),
        }

    def __init__(self, *args, **kwargs):
        from django.conf import settings

        super().__init__(*args, **kwargs)
        _campos_das_regras_da_instalacao(self, settings)
        queryset = diarias_elegiveis_para_reembolso()
        if self.instance.pk and self.instance.diaria_id:
            queryset = queryset | Diaria.objects.filter(pk=self.instance.diaria_id)
        self.fields['diaria'].queryset = queryset

    def rotas_veiculo_proprio(self):
        """Por diária elegível: ida e volta previstas e link de rota, para o operador consultar os km."""
        from types import SimpleNamespace

        rotas = {}
        for diaria in self.fields['diaria'].queryset:
            trechos = [SimpleNamespace(**t) for t in trechos_iniciais_da_diaria(diaria)]
            rotas[str(diaria.pk)] = {
                'trechos': [f"{t.origem} → {t.destino} ({t.data:%d/%m/%Y})" for t in trechos],
                'url': url_rota_google_maps(trechos),
            }
        return rotas


class JetonForm(forms.ModelForm):
    """Formulário para lançamentos de jeton."""

    class Meta:
        model = Jeton
        fields = ['numero_sequencial', 'processo', 'beneficiario', 'reuniao', 'data_evento', 'local_evento', 'valor_total']
        widgets = {
            'numero_sequencial': forms.TextInput(attrs={'class': 'form-control'}),
            'processo': forms.Select(attrs={'class': 'form-select'}),
            'beneficiario': forms.Select(attrs={'class': 'form-select'}),
            'reuniao': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ex: Março/2026 ou 15ª Sessão'}),
            'data_evento': forms.DateInput(format='%Y-%m-%d', attrs={'class': 'form-control', 'type': 'date'}),
            'local_evento': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Local de realização da reunião/sessão'}),
            'valor_total': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01'}),
        }


class AuxilioForm(forms.ModelForm):
    """Formulário para auxílios de representação."""

    class Meta:
        model = AuxilioRepresentacao
        fields = ['numero_sequencial', 'processo', 'beneficiario', 'objetivo', 'data_evento', 'local_evento', 'valor_total']
        widgets = {
            'numero_sequencial': forms.TextInput(attrs={'class': 'form-control'}),
            'processo': forms.Select(attrs={'class': 'form-select'}),
            'beneficiario': forms.Select(attrs={'class': 'form-select'}),
            'objetivo': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Motivo ou evento da representação'}),
            'data_evento': forms.DateInput(format='%Y-%m-%d', attrs={'class': 'form-control', 'type': 'date'}),
            'local_evento': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Local do evento ou ato de representação'}),
            'valor_total': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01'}),
        }


class TabelaValoresUnitariosForm(forms.ModelForm):
    """Formulário para manutenção da tabela de valores unitários."""

    class Meta:
        model = Tabela_Valores_Unitarios_Verbas_Indenizatorias
        fields = ['tipo', 'cargo_funcao', 'valor_unitario']
        widgets = {
            'tipo': forms.Select(attrs={'class': 'form-select'}),
            'cargo_funcao': forms.Select(attrs={'class': 'form-select'}),
            'valor_unitario': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01'}),
        }


ComprovanteDiariaFormSet = inlineformset_factory(
    PrestacaoContasDiaria,
    DocumentoComprovacao,
    fields=['tipo', 'ordem', 'arquivo'],
    extra=1,
    can_delete=True,
    widgets={
        'tipo': forms.Select(attrs={'class': 'form-select form-select-sm'}),
        'ordem': forms.NumberInput(attrs={'class': 'form-control form-control-sm', 'style': 'width: 60px'}),
        'arquivo': forms.ClearableFileInput(attrs={'class': 'form-control form-control-sm'}),
    },
)


_CAMPO_CHOICES = [('', '---------')] + sorted(
    [(c, c) for c in _CAMPOS_PERMITIDOS_CONTINGENCIA_DIARIA]
)


class ContingenciaDiariaForm(forms.Form):
    """Formulário para abrir uma contingência de retificação em uma diária."""

    campo_corrigido = forms.ChoiceField(
        label="Campo a Corrigir",
        choices=_CAMPO_CHOICES,
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    valor_anterior = forms.CharField(
        label="Valor Atual (referência)",
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-control'}),
    )
    valor_proposto = forms.CharField(
        label="Novo Valor",
        widget=forms.TextInput(attrs={'class': 'form-control'}),
    )
    justificativa = forms.CharField(
        label="Justificativa",
        widget=forms.Textarea(attrs={'class': 'form-control', 'rows': 4}),
    )

    def clean_campo_corrigido(self):
        campo = self.cleaned_data.get('campo_corrigido')
        if campo not in _CAMPOS_PERMITIDOS_CONTINGENCIA_DIARIA:
            raise forms.ValidationError("Campo não permitido para retificação via contingência.")
        return campo
