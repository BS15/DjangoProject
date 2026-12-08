"""Formulários das telas de valores a receber (a regra fica nos serviços e no workflow)."""

from django import forms

from apps.cadastros.models import Credor
from apps.pagamentos.models import DevolucaoProcessual, Processo
from apps.valores_receber.models import ValorAReceber

_DATA = {"type": "date", "class": "form-control"}


class ValorAReceberForm(forms.ModelForm):
    """Novo valor a receber (manual) e correção durante a apuração."""

    processo_origem = forms.ModelChoiceField(
        queryset=Processo.objects.all(), widget=forms.NumberInput(attrs={"class": "form-control"}),
        label="Nº do processo de origem", to_field_name="pk",
    )

    class Meta:
        model = ValorAReceber
        fields = ["processo_origem", "motivo", "natureza", "tipo_devedor", "devedor", "valor", "descricao",
                  "data_limite"]
        widgets = {
            "motivo": forms.Select(attrs={"class": "form-select"}),
            "natureza": forms.Select(attrs={"class": "form-select"}),
            "tipo_devedor": forms.Select(attrs={"class": "form-select"}),
            "devedor": forms.Select(attrs={"class": "form-select"}),
            "valor": forms.NumberInput(attrs={"class": "form-control", "step": "0.01", "min": "0.01"}),
            "descricao": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "data_limite": forms.DateInput(format="%Y-%m-%d", attrs=_DATA),
        }
        help_texts = {
            "devedor": "Pode ficar em branco numa irregularidade ainda em apuração (responsável a designar).",
            "natureza": "Irregularidade passa por notificação e defesa antes da cobrança.",
        }

    def __init__(self, *args, edicao=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["devedor"].queryset = Credor.objects.order_by("nome")
        self.fields["devedor"].required = False
        if edicao:
            for campo in ("processo_origem", "natureza"):
                self.fields.pop(campo)


class NotificacaoForm(forms.Form):
    notificacao = forms.FileField(label="Notificação enviada (PDF)")
    notificado_em = forms.DateField(label="Notificado em", widget=forms.DateInput(attrs=_DATA))
    prazo_defesa = forms.DateField(label="Prazo para defesa", widget=forms.DateInput(attrs=_DATA))


class DefesaForm(forms.Form):
    defesa = forms.FileField(label="Defesa apresentada (PDF)")
    recebida_em = forms.DateField(label="Recebida em", widget=forms.DateInput(attrs=_DATA))


class DecisaoForm(forms.Form):
    decisao = forms.ChoiceField(choices=[("rejeitar", "Rejeitar a defesa (ou prazo vencido): cobrar"),
                                         ("acolher", "Acolher a defesa: nada a cobrar")],
                                widget=forms.RadioSelect)
    fundamentacao = forms.CharField(label="Fundamentação", widget=forms.Textarea(attrs={"class": "form-control", "rows": 3}))


class JustificativaForm(forms.Form):
    justificativa = forms.CharField(label="Justificativa", widget=forms.Textarea(attrs={"class": "form-control", "rows": 2}))


class AutorizacaoDescontoForm(forms.Form):
    arquivo = forms.FileField(label="Termo de autorização de desconto em folha (assinado)")


class RecebimentoForm(forms.Form):
    valor = forms.DecimalField(label="Valor recebido", max_digits=15, decimal_places=2, min_value=0.01,
                               widget=forms.NumberInput(attrs={"class": "form-control", "step": "0.01"}))
    data = forms.DateField(label="Data", widget=forms.DateInput(attrs=_DATA))
    forma = forms.ChoiceField(label="Forma", choices=DevolucaoProcessual.FORMA_CHOICES,
                              widget=forms.Select(attrs={"class": "form-select"}))
    processo_compensacao = forms.ModelChoiceField(
        queryset=Processo.objects.all(), required=False, label="Processo da compensação (nº)",
        widget=forms.NumberInput(attrs={"class": "form-control"}),
    )
    comprovante = forms.FileField(label="Comprovante")
    observacao = forms.CharField(label="Observação", required=False,
                                 widget=forms.TextInput(attrs={"class": "form-control"}))


class DispensaContraditorioForm(forms.Form):
    justificativa = forms.CharField(
        label="Por que cobrar sem notificação e defesa?",
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 2}),
        help_text="Ex.: o devedor já reconheceu o débito e quer devolver; credor que devolve espontaneamente.",
    )
    ciente = forms.BooleanField(label="Estou ciente de que a cobrança seguirá sem contraditório", required=True)


class AjusteContingenciaForm(forms.Form):
    """Ajuste fora do fluxo: vira contingência, com aprovação e trilha (campos vazios não mudam)."""

    valor = forms.DecimalField(label="Novo valor", required=False, max_digits=15, decimal_places=2, min_value=0.01,
                               widget=forms.NumberInput(attrs={"class": "form-control", "step": "0.01"}))
    devedor = forms.ModelChoiceField(queryset=Credor.objects.order_by("nome"), required=False, label="Novo devedor",
                                     widget=forms.Select(attrs={"class": "form-select"}))
    tipo_devedor = forms.ChoiceField(label="Quem devolve", required=False,
                                     choices=[("", "— manter —")] + ValorAReceber.TIPO_DEVEDOR_CHOICES,
                                     widget=forms.Select(attrs={"class": "form-select"}))
    natureza = forms.ChoiceField(label="Natureza", required=False,
                                 choices=[("", "— manter —")] + ValorAReceber.NATUREZA_CHOICES,
                                 widget=forms.Select(attrs={"class": "form-select"}))
    motivo = forms.ChoiceField(label="Motivo", required=False,
                               choices=[("", "— manter —")] + ValorAReceber.MOTIVO_CHOICES,
                               widget=forms.Select(attrs={"class": "form-select"}))
    justificativa = forms.CharField(label="Justificativa da contingência",
                                    widget=forms.Textarea(attrs={"class": "form-control", "rows": 2}))

    def ajuste(self) -> dict:
        dados = self.cleaned_data
        ajuste = {c: dados.get(c) for c in ("valor", "tipo_devedor", "natureza", "motivo")}
        if ajuste["valor"] is not None:
            ajuste["valor"] = str(ajuste["valor"])
        if dados.get("devedor"):
            ajuste["devedor_id"] = dados["devedor"].pk
        return {c: v for c, v in ajuste.items() if v not in (None, "")}
