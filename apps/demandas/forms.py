"""Formulários da caixa de entrada (a regra fica nos serviços e no workflow)."""

from django import forms

from apps.cadastros.models import Credor
from apps.demandas.models import Demanda
from apps.pagamentos.models import Processo
from commons.shared.file_validators import validar_arquivo_seguro

_DATA = {"type": "date", "class": "form-control"}


class _VariosArquivosInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class VariosArquivosField(forms.FileField):
    """Campo de upload com vários arquivos (``multiple``); devolve a lista de arquivos validados."""

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("widget", _VariosArquivosInput(attrs={"class": "form-control", "multiple": True}))
        kwargs.setdefault("validators", [validar_arquivo_seguro])
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        limpar = super().clean
        if isinstance(data, (list, tuple)):
            return [limpar(d, initial) for d in data]
        return [limpar(data, initial)] if data else []


class DemandaForm(forms.ModelForm):
    """Cadastro manual de demanda (com os arquivos recebidos) e correção dos dados na triagem."""

    arquivos = VariosArquivosField(label="Documentos recebidos", required=False,
                                   help_text="Selecione todos os arquivos recebidos (PDF ou imagem).")

    class Meta:
        model = Demanda
        fields = ["origem", "protocolo_externo", "recebida_em", "remetente_nome", "remetente_contato", "assunto",
                  "credor", "tipo_pagamento", "subtipo_pagamento", "numero_documento", "valor_informado",
                  "vencimento_informado", "descricao"]
        widgets = {
            "origem": forms.Select(attrs={"class": "form-select"}),
            "protocolo_externo": forms.TextInput(attrs={"class": "form-control"}),
            "recebida_em": forms.DateInput(format="%Y-%m-%d", attrs=_DATA),
            "remetente_nome": forms.TextInput(attrs={"class": "form-control"}),
            "remetente_contato": forms.TextInput(attrs={"class": "form-control"}),
            "assunto": forms.TextInput(attrs={"class": "form-control"}),
            "credor": forms.Select(attrs={"class": "form-select"}),
            "tipo_pagamento": forms.Select(attrs={"class": "form-select"}),
            "subtipo_pagamento": forms.Select(attrs={"class": "form-select"}),
            "numero_documento": forms.TextInput(attrs={"class": "form-control"}),
            "valor_informado": forms.NumberInput(attrs={"class": "form-control", "step": "0.01", "min": "0"}),
            "vencimento_informado": forms.DateInput(format="%Y-%m-%d", attrs=_DATA),
            "descricao": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
        }

    def __init__(self, *args, edicao=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["origem"].choices = Demanda.ORIGENS_MANUAIS
        self.fields["credor"].queryset = Credor.objects.order_by("nome")
        self.fields["recebida_em"].required = False
        if edicao:
            del self.fields["arquivos"]
            if self.instance and self.instance.origem == Demanda.ORIGEM_SISTEMA_PROCESSOS:
                del self.fields["origem"]
        else:
            self.fields["arquivos"].required = True


class JustificativaForm(forms.Form):
    justificativa = forms.CharField(label="Justificativa", widget=forms.Textarea(attrs={"class": "form-control", "rows": 3}))


class ReenvioForm(forms.Form):
    arquivos = VariosArquivosField(label="Documentos corrigidos")
    observacao = forms.CharField(label="Observação", required=False,
                                 widget=forms.Textarea(attrs={"class": "form-control", "rows": 2}))


class JuntarForm(forms.Form):
    processo = forms.ModelChoiceField(
        queryset=Processo.objects.all(), widget=forms.NumberInput(attrs={"class": "form-control"}),
        label="Nº do processo", to_field_name="pk",
    )
    ciente = forms.BooleanField(label="Estou ciente dos avisos desta demanda", required=False)
