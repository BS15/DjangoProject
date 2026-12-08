"""Formulários de entrada e validação para o fluxo principal de processos."""

import datetime

from django import forms
from django.conf import settings
from django.forms import inlineformset_factory
from django.utils import timezone

from apps.cadastros.models import ContasBancarias
from apps.pagamentos.domain_models import (
    ContaFixa,
    Contrato,
    eh_tipo_parcelas_de_contrato,
)
from apps.pagamentos.models import (
    ComprovanteDePagamento,
    Devolucao,
    DocumentoOrcamentario,
    DocumentoProcesso,
    Pendencia,
    Processo,
    StatusChoicesPendencias,
    SubtiposDePagamento,
    TiposDePagamento,
)
from apps.pagamentos.validators import validar_regras_processo
from apps.retencoes.models import DadosContribuinte


def vencimento_padrao(hoje=None):
    """Entrada + PAGAMENTOS_VENCIMENTO_PADRAO_DIAS (dias corridos), ou None se a instalação não usa prazo padrão."""
    dias = int(getattr(settings, "PAGAMENTOS_VENCIMENTO_PADRAO_DIAS", 0) or 0)
    if dias <= 0:
        return None
    return (hoje or timezone.localdate()) + datetime.timedelta(days=dias)

SUPRIMENTO_DE_FUNDOS = 'SUPRIMENTO DE FUNDOS'
VERBAS_INDENIZATORIAS = 'VERBAS INDENIZATÓRIAS'
IMPOSTOS = 'IMPOSTOS'
# Tipos que nascem só no módulo de origem: concessão do suprimento, agrupamento de verbas e
# agrupamento de retenções em recolhimento (apps/retencoes/services/impostos.py).
TIPOS_PAGAMENTO_RESERVADOS = (SUPRIMENTO_DE_FUNDOS, VERBAS_INDENIZATORIAS, IMPOSTOS)


class SubtipoPagamentoSelect(forms.Select):
    """Select de subtipos que marca cada opção com o tipo de pagamento (``data-tipo``).

    O script da capa usa o atributo para mostrar só os subtipos do tipo escolhido.
    """

    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        option = super().create_option(name, value, label, selected, index, subindex=subindex, attrs=attrs)
        instancia = getattr(value, "instance", None)
        if instancia is not None:
            option["attrs"]["data-tipo"] = str(instancia.tipo_pagamento_id)
        return option


class ProcessoForm(forms.ModelForm):
    """Formulário principal de Processo com bloqueios por estágio e filtros de domínio."""

    n_nota_empenho = forms.CharField(required=False, widget=forms.TextInput(attrs={'class': 'form-control'}))
    data_empenho = forms.DateField(
        required=False,
        input_formats=['%Y-%m-%d'],
        widget=forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date', 'class': 'form-control'}),
    )
    ano_exercicio = forms.ChoiceField(
        required=False,
        choices=[('', '---------')] + [(y, y) for y in range(2020, 2035)],
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    siscac_file = forms.FileField(
        required=False,
        label='PDF do SISCAC (documento orçamentário)',
        widget=forms.FileInput(attrs={'class': 'form-control', 'accept': '.pdf'}),
    )

    MENSAGEM_SISCAC_OBRIGATORIO = 'Anexe o PDF do SISCAC (documento orçamentário) para registrar o empenho.'

    class Meta:
        model = Processo
        # Valores bruto/líquido derivam dos documentos fiscais e retenções (ou do domínio de origem:
        # verbas, suprimento, recolhimento de impostos); a data de pagamento é definida ao vincular
        # o comprovante. Nenhum dos três é informado na capa do processo.
        # estado/workflow_versao só mudam pelo motor de workflow, nunca por formulário.
        exclude = ['estado', 'workflow_versao', 'reuniao_conselho', 'valor_bruto', 'valor_liquido', 'data_pagamento']
        widgets = {
            'extraorcamentario': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'credor': forms.Select(attrs={'class': 'form-select'}),
            'conta': forms.Select(attrs={'class': 'form-select'}),
            'tipo_pagamento': forms.Select(attrs={'class': 'form-select'}),
            'subtipo_pagamento': SubtipoPagamentoSelect(attrs={'class': 'form-select', 'data-subtipo-pagamento': ''}),
            'contrato': forms.Select(attrs={'class': 'form-select', 'data-parcela-contrato': ''}),
            'parcela_numero': forms.NumberInput(attrs={'class': 'form-control', 'min': 1, 'data-parcela-contrato': ''}),
            'forma_pagamento': forms.Select(attrs={'class': 'form-select'}),
            'data_vencimento': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date', 'class': 'form-control'}),
            'detalhamento': forms.TextInput(attrs={'class': 'form-control'}),
            'observacao': forms.TextInput(attrs={'class': 'form-control'}),
            'tag': forms.Select(attrs={'class': 'form-select'})
        }

    def __init__(self, *args, **kwargs):
        """Configura obrigatoriedade, travas por status e querysets contextuais."""
        super().__init__(*args, **kwargs)

        campos_obrigatorios = [
            'credor', 'data_vencimento',
            'tipo_pagamento', 'forma_pagamento'
        ]

        for field_name in self.fields:
            if field_name in campos_obrigatorios:
                self.fields[field_name].required = True
            else:
                self.fields[field_name].required = False

        # Nota sem boleto nem vencimento: com prazo padrão configurado na instalação, o cadastro sugere
        # entrada + N dias e aceita o campo vazio (aplica o prazo); o operador pode trocar a data.
        self._vencimento_padrao = None
        if not (self.instance and self.instance.pk) and 'data_vencimento' in self.fields:
            self._vencimento_padrao = vencimento_padrao()
            if self._vencimento_padrao:
                self.fields['data_vencimento'].required = False
                self.fields['data_vencimento'].initial = self._vencimento_padrao
                self.fields['data_vencimento'].help_text = (
                    f"Sem vencimento no documento: prazo padrão de {settings.PAGAMENTOS_VENCIMENTO_PADRAO_DIAS} "
                    "dias corridos a partir da entrada. Altere se o credor informar outra data."
                )

        # Estados com bloqueio de formulário (definição do workflow) travam o credor.
        self.credor_travado = bool(self.instance and self.instance.pk and self.instance.bloqueio != "nenhum")

        if self.instance and self.instance.pk:
            self.fields['n_nota_empenho'].initial = self.instance.n_nota_empenho
            self.fields['data_empenho'].initial = self.instance.data_empenho
            self.fields['ano_exercicio'].initial = self.instance.ano_exercicio

        if self.credor_travado and 'credor' in self.fields:
            self.fields['credor'].widget.attrs['disabled'] = 'disabled'
            self.fields['credor'].widget.attrs['class'] = self.fields['credor'].widget.attrs.get('class', '') + ' bg-light'
            self.fields['credor'].required = False

        # Tipos reservados nascem só no módulo de origem (suprimentos, verbas, recolhimento de impostos):
        # não podem ser escolhidos na capa, salvo pelo processo que já é daquele tipo.
        tipo_atual = ''
        if self.instance and self.instance.pk and self.instance.tipo_pagamento:
            tipo_atual = (self.instance.tipo_pagamento.tipo_pagamento or '').upper()
        qs = TiposDePagamento.objects.all()
        for reservado in TIPOS_PAGAMENTO_RESERVADOS:
            if reservado != tipo_atual:
                qs = qs.exclude(tipo_pagamento__iexact=reservado)
        self.fields['tipo_pagamento'].queryset = qs
        subtipos = SubtiposDePagamento.objects.filter(tipo_pagamento__in=qs).select_related('tipo_pagamento')
        if self.instance and self.instance.pk and self.instance.subtipo_pagamento_id:
            subtipos = subtipos.filter(ativo=True) | SubtiposDePagamento.objects.filter(
                pk=self.instance.subtipo_pagamento_id
            )
        else:
            subtipos = subtipos.filter(ativo=True)
        self.fields['subtipo_pagamento'].queryset = subtipos.distinct()
        self.fields['subtipo_pagamento'].empty_label = '— sem subtipo —'

        # Contrato e parcela: só no tipo PARCELAS DE CONTRATO (o script da capa esconde nos demais).
        # Lista os contratos ativos e mantém o atual, mesmo inativo.
        contratos = Contrato.objects.filter(ativo=True)
        if self.instance and self.instance.pk and self.instance.contrato_id:
            contratos = contratos | Contrato.objects.filter(pk=self.instance.contrato_id)
        self.fields['contrato'].queryset = contratos.select_related('credor').distinct().order_by('numero')
        self.fields['contrato'].help_text = (
            'Parcela de contrato (medição ou etapa já executada): o credor deve ser o contratado.'
        )
        for opcao_tipo in qs:
            if eh_tipo_parcelas_de_contrato(opcao_tipo):
                self.fields['tipo_pagamento'].widget.attrs['data-tipo-parcelas-contrato'] = str(opcao_tipo.pk)

        contribuinte = DadosContribuinte.objects.first()
        if contribuinte:
            self.fields['conta'].queryset = ContasBancarias.objects.filter(
                titular__cpf_cnpj=contribuinte.cnpj
            )
        else:
            self.fields['conta'].queryset = ContasBancarias.objects.none()

    def clean_data_vencimento(self):
        """Vazio no cadastro com prazo padrão configurado: aplica entrada + N dias."""
        data = self.cleaned_data.get('data_vencimento')
        if not data and getattr(self, '_vencimento_padrao', None):
            return self._vencimento_padrao
        return data

    def clean_credor(self):
        """Preserva o credor original quando o processo está em estágio bloqueado."""
        credor_enviado = self.cleaned_data.get('credor')
        if getattr(self, 'credor_travado', False):
            return self.instance.credor
        return credor_enviado

    def clean(self):
        """Aplica validações de negócio do processo e agrega erros no formulário."""
        cleaned_data = super().clean()
        erros_processo = validar_regras_processo(cleaned_data)
        if erros_processo:
            for field, error in erros_processo.items():
                self.add_error(field, error)
        self._validar_empenho(cleaned_data)
        return cleaned_data

    def _dados_empenho(self):
        """Empenho informado na capa: (número, data, ano) já normalizados."""
        cd = getattr(self, 'cleaned_data', {}) or {}
        numero = (cd.get('n_nota_empenho') or '').strip()
        data = cd.get('data_empenho')
        ano = cd.get('ano_exercicio')
        ano = int(ano) if ano not in (None, '') else None
        return numero, data, ano

    def _empenho_mudou(self):
        """Indica se o empenho da capa difere do documento orçamentário atual."""
        numero, data, ano = self._dados_empenho()
        if not (numero or data or ano):
            return False
        atual = self.instance.documento_orcamentario_principal if self.instance.pk else None
        return (
            not atual
            or (atual.numero_nota_empenho or '') != numero
            or atual.data_empenho != data
            or (ano is not None and atual.ano_exercicio != ano)
        )

    def _instancia_tem_lastro_orcamentario(self):
        """O processo já tem PDF orçamentário (documento orçamentário completo ou anexo)."""
        from apps.pagamentos.views.pre_payment.helpers import (
            TIPO_DOCUMENTO_ORCAMENTARIO,
            _documento_orcamentario_completo,
        )

        if not self.instance.pk:
            return False
        if _documento_orcamentario_completo(self.instance):
            return True
        return (
            self.instance.documentos.filter(tipo__tipo_documento__iexact=TIPO_DOCUMENTO_ORCAMENTARIO)
            .exclude(arquivo='')
            .exists()
        )

    def _validar_empenho(self, cleaned_data):
        """Empenho na capa só é gravado com número, data e lastro em PDF do SISCAC."""
        numero, data, _ano = self._dados_empenho()
        arquivo = cleaned_data.get('siscac_file')
        if arquivo and not (numero and data):
            self.add_error('siscac_file', 'Informe o número e a data do empenho para anexar o PDF do SISCAC.')
            return
        if not self._empenho_mudou():
            return
        if not numero:
            self.add_error('n_nota_empenho', 'Informe o número da nota de empenho.')
        if not data:
            self.add_error('data_empenho', 'Informe a data do empenho.')
        if not arquivo and not self._instancia_tem_lastro_orcamentario():
            self.add_error('siscac_file', self.MENSAGEM_SISCAC_OBRIGATORIO)

    def salvar_empenho(self, processo):
        """Grava o empenho da capa (com o PDF do SISCAC) no processo já salvo.

        Usa a mesma rotina do modal "A Empenhar": o PDF entra como documento
        "DOCUMENTOS ORÇAMENTÁRIOS" na posição 1 e origina o `DocumentoOrcamentario`.
        """
        from apps.pagamentos.views.pre_payment.helpers import (
            _registrar_empenho_e_anexar_siscac,
        )

        arquivo = self.cleaned_data.get('siscac_file')
        if not (arquivo or self._empenho_mudou()):
            return
        numero, data, ano = self._dados_empenho()
        _registrar_empenho_e_anexar_siscac(processo, numero, data.isoformat(), arquivo, ano_exercicio=ano)

    def save(self, commit=True):
        processo = super().save(commit=commit)
        if commit:
            self.salvar_empenho(processo)
        return processo


class ProcessoCapaEdicaoForm(ProcessoForm):
    """Formulário de edição da capa sem campos de controle interno."""

    class Meta(ProcessoForm.Meta):
        exclude = ProcessoForm.Meta.exclude + [
            'n_pagamento_siscac',
            'em_contingencia',
            'arquivo_final',
        ]


class DocumentoProcessoInlineForm(forms.ModelForm):
    """Form do inline de documentos com fallback de ordem para evitar falso obrigatório."""

    class Meta:
        model = DocumentoProcesso
        fields = ['tipo', 'ordem', 'arquivo']

    def __init__(self, *args, **kwargs):
        tipo_queryset = kwargs.pop('tipo_queryset', None)
        super().__init__(*args, **kwargs)
        self.fields['ordem'].required = False
        if tipo_queryset is not None:
            self.fields['tipo'].queryset = tipo_queryset

    def has_changed(self):
        """Trata linhas novas sem arquivo como não alteradas.

        O JS (ensureTipoSelection + syncOrderFields) preenche automaticamente os campos
        'tipo' e 'ordem' de linhas adicionadas via "Adicionar Documento" sem arquivo.
        Isso faria o Django tentar salvar uma linha incompleta ("documento fantasma"),
        bloqueando a persistência de alterações legítimas em documentos já existentes.

        Retornando False aqui, linhas novas sem arquivo são silenciosamente descartadas
        sem exibir erros de validação.
        """
        if not self.instance.pk:
            arquivo_key = self.add_prefix('arquivo')
            if not self.files.get(arquivo_key):
                return False
        return super().has_changed()

    def clean(self):
        cleaned_data = super().clean()

        if cleaned_data.get('DELETE'):
            return cleaned_data

        tem_dados_documento = any(
            cleaned_data.get(campo) is not None and cleaned_data.get(campo) != ''
            for campo in ('tipo', 'arquivo')
        )

        if tem_dados_documento and not cleaned_data.get('ordem'):
            cleaned_data['ordem'] = self.instance.ordem or 1

        return cleaned_data


DocumentoFormSet = inlineformset_factory(
    Processo,
    DocumentoProcesso,
    form=DocumentoProcessoInlineForm,
    fields=['tipo', 'ordem', 'arquivo'],
    extra=1,
    can_delete=True,
    widgets={
        'tipo': forms.Select(attrs={'class': 'form-select form-select-sm'}),
        'ordem': forms.NumberInput(attrs={'class': 'form-control form-control-sm', 'style': 'width: 60px'}),
        'arquivo': forms.ClearableFileInput(attrs={'class': 'form-control form-control-sm'}),
    }
)

DocumentoOrcamentarioFormSet = inlineformset_factory(
    Processo,
    DocumentoOrcamentario,
    fields=['numero_nota_empenho', 'data_empenho', 'ano_exercicio'],
    extra=1,
    can_delete=False,
    widgets={
        'numero_nota_empenho': forms.TextInput(attrs={'class': 'form-control form-control-sm'}),
        'data_empenho': forms.DateInput(format='%Y-%m-%d', attrs={'class': 'form-control form-control-sm', 'type': 'date'}),
        'ano_exercicio': forms.Select(attrs={'class': 'form-select form-select-sm'}),
    },
)

ComprovanteDePagamentoFormSet = inlineformset_factory(
    Processo,
    ComprovanteDePagamento,
    fields=['numero_comprovante', 'credor_nome', 'valor_pago', 'data_pagamento', 'arquivo'],
    extra=1,
    can_delete=True,
    widgets={
        'numero_comprovante': forms.TextInput(attrs={'class': 'form-control form-control-sm', 'placeholder': 'Nº do comprovante'}),
        'credor_nome': forms.TextInput(attrs={'class': 'form-control form-control-sm'}),
        'valor_pago': forms.NumberInput(attrs={'class': 'form-control form-control-sm dinheiro'}),
        'data_pagamento': forms.DateInput(format='%Y-%m-%d', attrs={'class': 'form-control form-control-sm', 'type': 'date'}),
        'arquivo': forms.ClearableFileInput(attrs={'class': 'form-control form-control-sm'}),
    },
)


class PendenciaForm(forms.ModelForm):
    """Formulário de pendência que injeta status padrão na criação."""

    class Meta:
        model = Pendencia
        fields = ['tipo', 'descricao']
        widgets = {
            'tipo': forms.Select(attrs={'class': 'form-select form-select-sm'}),
            'descricao': forms.TextInput(attrs={'class': 'form-control form-control-sm', 'placeholder': 'Descreva a pendência detalhadamente...', 'maxlength': 200}),
        }

    def save(self, commit=True):
        """Salva pendência e garante status inicial ``A RESOLVER`` quando ausente."""
        pendencia = super().save(commit=False)

        if not pendencia.status:
            status_obj, _ = StatusChoicesPendencias.objects.get_or_create(
                opcao_status__iexact='A RESOLVER',
                defaults={'opcao_status': 'A RESOLVER'}
            )
            pendencia.status = status_obj

        if commit:
            pendencia.save()
        return pendencia


PendenciaFormSet = inlineformset_factory(
    Processo, Pendencia,
    form=PendenciaForm,
    extra=1,
    can_delete=True
)


class DevolucaoForm(forms.ModelForm):
    """Formulário para registrar devoluções vinculadas a um processo."""

    class Meta:
        model = Devolucao
        fields = ['valor_devolvido', 'data_devolucao', 'motivo', 'comprovante']
        widgets = {
            'valor_devolvido': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01'}),
            'data_devolucao': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date', 'class': 'form-control'}),
            'motivo': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
            'comprovante': forms.ClearableFileInput(attrs={'class': 'form-control'}),
        }


class ContratoForm(forms.ModelForm):
    """Cadastro de contrato pago em parcelas."""

    class Meta:
        model = Contrato
        fields = [
            "numero", "credor", "objeto", "valor_total", "quantidade_parcelas",
            "data_inicio", "data_fim", "fiscal", "ativo",
        ]
        widgets = {
            "numero": forms.TextInput(attrs={"class": "form-control"}),
            "credor": forms.Select(attrs={"class": "form-select"}),
            "objeto": forms.TextInput(attrs={"class": "form-control"}),
            "valor_total": forms.NumberInput(attrs={"class": "form-control", "step": "0.01", "min": "0.01"}),
            "quantidade_parcelas": forms.NumberInput(attrs={"class": "form-control", "min": 1}),
            "data_inicio": forms.DateInput(format='%Y-%m-%d', attrs={"class": "form-control", "type": "date"}),
            "data_fim": forms.DateInput(format='%Y-%m-%d', attrs={"class": "form-control", "type": "date"}),
            "fiscal": forms.Select(attrs={"class": "form-select"}),
            "ativo": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }

    def __init__(self, *args, **kwargs):
        """Fiscal: só usuários do grupo FISCAL DE CONTRATO."""
        super().__init__(*args, **kwargs)
        from django.contrib.auth import get_user_model

        self.fields["fiscal"].queryset = (
            get_user_model().objects.filter(groups__name="FISCAL DE CONTRATO").order_by("first_name", "last_name")
        )
        self.fields["credor"].queryset = self.fields["credor"].queryset.order_by("nome")

    def clean_valor_total(self):
        """O valor total não pode ficar abaixo do já comprometido em parcelas."""
        valor = self.cleaned_data.get("valor_total")
        if valor is not None and self.instance.pk and valor < self.instance.valor_comprometido:
            raise forms.ValidationError(
                f"As parcelas cadastradas já somam R$ {self.instance.valor_comprometido}; "
                "o valor total não pode ser menor."
            )
        return valor

    def clean_credor(self):
        """Contrato com parcelas não troca de contratado."""
        credor = self.cleaned_data.get("credor")
        if self.instance.pk and credor and credor.pk != self.instance.credor_id and self.instance.processos.exists():
            raise forms.ValidationError("O contrato já tem parcelas em processos; o contratado não pode mudar.")
        return credor


class ContaFixaForm(forms.ModelForm):
    """Formulário de conta fixa."""

    class Meta:
        model = ContaFixa
        fields = ["credor", "referencia", "dia_vencimento", "data_inicio", "ativa"]
        widgets = {
            "credor": forms.Select(attrs={"class": "form-select"}),
            "referencia": forms.TextInput(attrs={"class": "form-control"}),
            "dia_vencimento": forms.NumberInput(attrs={"class": "form-control", "min": 1, "max": 31}),
            "data_inicio": forms.DateInput(format='%Y-%m-%d', attrs={"class": "form-control", "type": "date"}),
            "ativa": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }
