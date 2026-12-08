"""Valor a receber: crédito do conselho contra um credor ou servidor, ligado ao processo de origem.

Um único registro cobre a devolução (credor que recebeu a mais) e o ressarcimento (servidor que
causou um custo ou que devolve saldo). O que muda o caminho é a **natureza**:

* ``acerto_regular`` — rotina, sem culpa: nasce A RECEBER (geralmente criado pelo fluxo de origem);
* ``irregularidade`` — exige contraditório: nasce EM APURAÇÃO, é notificado com prazo de defesa e
  só vira cobrança depois da decisão do ordenador.

Os recebimentos são ``pagamentos.DevolucaoProcessual`` (comprovante, data, forma), que podem ser
parciais; o fluxo está em ``workflows/valor_a_receber.yaml``.
"""

from __future__ import annotations

from decimal import Decimal

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Sum
from simple_history.models import HistoricalRecords

from commons.shared.file_validators import validar_arquivo_seguro
from commons.workflow.models import ObjetoComWorkflow


class ValorAReceber(ObjetoComWorkflow):
    """Valor que um credor ou servidor deve devolver ao conselho."""

    WORKFLOW = "valor_a_receber"

    DEVEDOR_CREDOR = "credor"
    DEVEDOR_SERVIDOR = "servidor"
    TIPO_DEVEDOR_CHOICES = [
        (DEVEDOR_CREDOR, "Credor (fornecedor ou terceiro)"),
        (DEVEDOR_SERVIDOR, "Servidor, conselheiro ou colaborador"),
    ]

    ACERTO_REGULAR = "acerto_regular"
    IRREGULARIDADE = "irregularidade"
    NATUREZA_CHOICES = [
        (ACERTO_REGULAR, "Acerto regular (rotina, sem contraditório)"),
        (IRREGULARIDADE, "Irregularidade (exige notificação e defesa)"),
    ]

    # Motivos: rótulo para relatórios e contabilidade; a natureza sugerida é só o padrão do formulário.
    MOTIVO_SALDO_SUPRIMENTO = "saldo_suprimento"
    MOTIVO_GLOSA_PRESTACAO = "glosa_prestacao"
    MOTIVO_DIARIA_NAO_UTILIZADA = "diaria_nao_utilizada"
    MOTIVO_CANCELAMENTO_APOS_PAGAMENTO = "cancelamento_apos_pagamento"
    MOTIVO_PAGAMENTO_A_MAIOR = "pagamento_a_maior"
    MOTIVO_PAGAMENTO_INDEVIDO = "pagamento_indevido"
    MOTIVO_MULTA_JUROS_ATRASO = "multa_juros_atraso"
    MOTIVO_OUTRO = "outro"
    MOTIVO_CHOICES = [
        (MOTIVO_SALDO_SUPRIMENTO, "Saldo não utilizado de suprimento de fundos"),
        (MOTIVO_GLOSA_PRESTACAO, "Glosa em prestação de contas"),
        (MOTIVO_DIARIA_NAO_UTILIZADA, "Diária não utilizada (viagem cancelada ou encurtada)"),
        (MOTIVO_CANCELAMENTO_APOS_PAGAMENTO, "Cancelamento após o pagamento"),
        (MOTIVO_PAGAMENTO_A_MAIOR, "Pagamento a maior (valor errado ou em duplicidade)"),
        (MOTIVO_PAGAMENTO_INDEVIDO, "Pagamento indevido (credor errado ou sem causa)"),
        (MOTIVO_MULTA_JUROS_ATRASO, "Multa e juros por atraso de pagamento"),
        (MOTIVO_OUTRO, "Outro"),
    ]
    NATUREZA_PADRAO_POR_MOTIVO = {
        MOTIVO_SALDO_SUPRIMENTO: ACERTO_REGULAR,
        MOTIVO_GLOSA_PRESTACAO: IRREGULARIDADE,
        MOTIVO_DIARIA_NAO_UTILIZADA: ACERTO_REGULAR,
        MOTIVO_CANCELAMENTO_APOS_PAGAMENTO: ACERTO_REGULAR,
        MOTIVO_PAGAMENTO_A_MAIOR: IRREGULARIDADE,
        MOTIVO_PAGAMENTO_INDEVIDO: IRREGULARIDADE,
        MOTIVO_MULTA_JUROS_ATRASO: IRREGULARIDADE,
        MOTIVO_OUTRO: IRREGULARIDADE,
    }

    tipo_devedor = models.CharField("Quem devolve", max_length=20, choices=TIPO_DEVEDOR_CHOICES)
    natureza = models.CharField("Natureza", max_length=20, choices=NATUREZA_CHOICES)
    motivo = models.CharField("Motivo", max_length=40, choices=MOTIVO_CHOICES)
    # Vazio só em apuração (ex.: multa de guia em atraso, responsável ainda não designado).
    devedor = models.ForeignKey(
        "cadastros.Credor", on_delete=models.PROTECT, null=True, blank=True,
        related_name="valores_a_receber", verbose_name="Devedor",
    )
    valor = models.DecimalField("Valor", max_digits=15, decimal_places=2,
                                validators=[MinValueValidator(Decimal("0.01"))])
    descricao = models.TextField("Descrição", help_text="O que aconteceu e como o valor foi apurado.")
    processo_origem = models.ForeignKey(
        "pagamentos.Processo", on_delete=models.PROTECT, related_name="valores_a_receber",
        verbose_name="Processo de origem",
    )
    # Vínculos opcionais com o fluxo que gerou o valor (o processo continua sendo a referência).
    diaria = models.ForeignKey(
        "verbas_indenizatorias.Diaria", on_delete=models.PROTECT, null=True, blank=True,
        related_name="valores_a_receber",
    )
    suprimento = models.ForeignKey(
        "suprimentos.SuprimentoDeFundos", on_delete=models.PROTECT, null=True, blank=True,
        related_name="valores_a_receber",
    )
    # Chave do fluxo de origem para geração automática idempotente (ex.: "recolhimento:12").
    chave_origem = models.CharField(max_length=80, blank=True, default="", db_index=True)
    gerado_automaticamente = models.BooleanField(default=False)
    data_limite = models.DateField("Recolher até", null=True, blank=True)

    # Contraditório (só irregularidade).
    notificacao = models.FileField("Notificação ao devedor", upload_to="valores_receber/notificacoes/",
                                   validators=[validar_arquivo_seguro], blank=True)
    notificado_em = models.DateField("Notificado em", null=True, blank=True)
    prazo_defesa = models.DateField("Prazo para defesa", null=True, blank=True)
    defesa = models.FileField("Defesa apresentada", upload_to="valores_receber/defesas/",
                              validators=[validar_arquivo_seguro], blank=True)
    defesa_recebida_em = models.DateField("Defesa recebida em", null=True, blank=True)
    decisao = models.TextField("Decisão sobre a defesa", blank=True, default="")
    decidido_por = models.ForeignKey(User, on_delete=models.PROTECT, null=True, blank=True,
                                     related_name="valores_a_receber_decididos")
    decidido_em = models.DateTimeField(null=True, blank=True)

    # Desconto em folha (servidor): só com autorização escrita (CLT art. 462); a folha é externa.
    autorizacao_desconto = models.FileField(
        "Autorização de desconto em folha", upload_to="valores_receber/autorizacoes/",
        validators=[validar_arquivo_seguro], blank=True,
    )

    justificativa_cancelamento = models.TextField(blank=True, default="")
    criado_por = models.ForeignKey(User, on_delete=models.PROTECT, null=True, blank=True,
                                   related_name="valores_a_receber_criados")
    criado_em = models.DateTimeField(auto_now_add=True)
    history = HistoricalRecords()

    class Meta:
        verbose_name = "Valor a receber"
        verbose_name_plural = "Valores a receber"
        ordering = ["-criado_em", "-id"]
        permissions = [
            ("pode_visualizar_valores_a_receber", "Pode consultar valores a receber"),
            ("pode_gerir_valores_a_receber", "Pode registrar e cobrar valores a receber"),
            ("pode_decidir_contraditorio", "Pode decidir a defesa em valores a receber"),
        ]

    def __str__(self):
        return f"Valor a receber #{self.pk} — {self.get_motivo_display()} — R$ {self.valor}"

    # ------------------------------------------------------------------ regras
    def clean(self):
        erros = {}
        if self.devedor_id and self.tipo_devedor == self.DEVEDOR_SERVIDOR and self.devedor.tipo != "PF":
            erros["devedor"] = "Servidor é pessoa física: escolha um cadastro PF."
        if self.diaria_id and self.diaria.processo_id and self.processo_origem_id \
                and self.diaria.processo_id != self.processo_origem_id:
            erros["diaria"] = "A diária não pertence ao processo de origem."
        if self.suprimento_id and self.suprimento.processo_id and self.processo_origem_id \
                and self.suprimento.processo_id != self.processo_origem_id:
            erros["suprimento"] = "O suprimento não pertence ao processo de origem."
        if erros:
            raise ValidationError(erros)

    @property
    def eh_irregularidade(self) -> bool:
        return self.natureza == self.IRREGULARIDADE

    @property
    def total_recebido(self) -> Decimal:
        if not self.pk:
            return Decimal(0)
        return self.recebimentos.aggregate(t=Sum("valor_devolvido"))["t"] or Decimal(0)

    @property
    def saldo_a_receber(self) -> Decimal:
        return max(Decimal(0), self.valor - self.total_recebido)

    @property
    def rotulo_relatorio(self) -> str:
        """Nome usado em relatórios: ressarcimento quando um servidor responde por irregularidade;
        devolução nos demais casos (credor, ou servidor devolvendo saldo de rotina)."""
        if self.tipo_devedor == self.DEVEDOR_SERVIDOR and self.eh_irregularidade:
            return "Ressarcimento"
        return "Devolução"
