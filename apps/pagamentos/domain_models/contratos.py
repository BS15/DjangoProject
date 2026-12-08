"""Contratos pagos em parcelas (medição ou etapa do cronograma físico-financeiro).

A Lei 14.133/2021 manda o contrato definir as condições de pagamento e os critérios de medição
(art. 92, V e VI) e veda o pagamento antecipado (art. 145): cada parcela só é paga depois de
executada e liquidada (Lei 4.320/1964, arts. 62 e 63). O GeCap registra o contrato com o valor
total e liga a ele cada processo do tipo PARCELAS DE CONTRATO, com o número da parcela; a soma
das parcelas não pode passar do valor total (aditivo aumenta ``valor_total``).

Serviços contínuos pagos todo mês (limpeza, vigilância) seguem em CONTAS FIXAS.
"""

from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Sum
from simple_history.models import HistoricalRecords

# Nome do tipo de pagamento ligado a contrato. Não pode conter "IMPOSTO" nem "SUPRIMENTO"
# (validators.py aplica regras a qualquer tipo com esses termos no nome).
PARCELAS_DE_CONTRATO = "PARCELAS DE CONTRATO"


def eh_tipo_parcelas_de_contrato(tipo_pagamento) -> bool:
    """O tipo de pagamento (instância ou nome) é o de parcelas de contrato."""
    nome = getattr(tipo_pagamento, "tipo_pagamento", tipo_pagamento) or ""
    return nome.strip().upper() == PARCELAS_DE_CONTRATO


class Contrato(models.Model):
    """Contrato com valor total pago em parcelas, cada uma num processo de pagamento."""

    numero = models.CharField("Número do contrato", max_length=50, unique=True, help_text="Ex.: CT-030/2026")
    credor = models.ForeignKey(
        "cadastros.Credor",
        on_delete=models.PROTECT,
        related_name="contratos",
        verbose_name="Contratado",
    )
    objeto = models.CharField("Objeto", max_length=255)
    valor_total = models.DecimalField(
        "Valor total (com aditivos)",
        max_digits=14,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    quantidade_parcelas = models.PositiveSmallIntegerField(
        "Parcelas previstas",
        null=True,
        blank=True,
        validators=[MinValueValidator(1)],
        help_text="Número de parcelas do cronograma físico-financeiro. Vazio = sem número fixo.",
    )
    data_inicio = models.DateField("Início da vigência")
    data_fim = models.DateField("Fim da vigência", null=True, blank=True)
    fiscal = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="contratos_fiscalizados",
        verbose_name="Fiscal do contrato",
    )
    ativo = models.BooleanField("Contrato ativo", default=True)
    history = HistoricalRecords()

    class Meta:
        verbose_name = "Contrato"
        verbose_name_plural = "Contratos"
        ordering = ["-ativo", "numero"]

    def __str__(self):
        """Número e contratado."""
        return f"{self.numero} - {self.credor.nome}"

    def clean(self):
        """Vigência coerente."""
        super().clean()
        if self.data_inicio and self.data_fim and self.data_fim < self.data_inicio:
            raise ValidationError({"data_fim": "O fim da vigência não pode ser anterior ao início."})

    # ------------------------------------------------------------------ saldo
    def processos_validos(self):
        """Processos de parcela que contam no saldo: todos menos os cancelados/anulados."""
        from apps.pagamentos.fluxo import estados_finais, estados_selados

        cancelados = set(estados_finais()) - set(estados_selados())
        return self.processos.exclude(estado__in=cancelados)

    @property
    def valor_comprometido(self) -> Decimal:
        """Soma do valor bruto das parcelas cadastradas (pagas ou em andamento)."""
        return self.processos_validos().aggregate(t=Sum("valor_bruto"))["t"] or Decimal(0)

    @property
    def valor_pago(self) -> Decimal:
        """Soma do valor bruto das parcelas já pagas (estado selado, pós-pagamento)."""
        from apps.pagamentos.fluxo import estados_selados

        return (
            self.processos.filter(estado__in=estados_selados()).aggregate(t=Sum("valor_bruto"))["t"]
            or Decimal(0)
        )

    @property
    def saldo(self) -> Decimal:
        """Valor total menos o comprometido em parcelas."""
        return self.valor_total - self.valor_comprometido

    @property
    def proxima_parcela(self) -> int:
        """Próximo número de parcela livre."""
        ultima = self.processos_validos().aggregate(m=models.Max("parcela_numero"))["m"] or 0
        return ultima + 1


def validar_parcela_de_contrato(processo) -> dict:
    """Regras de um processo de parcela de contrato; devolve ``{campo: mensagem}``.

    Vale para qualquer processo com contrato ou do tipo PARCELAS DE CONTRATO:
    contrato e número da parcela obrigatórios, credor igual ao do contrato, parcela sem repetição,
    número dentro das parcelas previstas e soma das parcelas até o valor total do contrato
    (erro no campo ``contrato``, porque o valor bruto não é campo da capa).
    """
    erros = {}
    tipo = processo.tipo_pagamento if processo.tipo_pagamento_id else None
    eh_parcela = eh_tipo_parcelas_de_contrato(tipo)
    contrato = processo.contrato if processo.contrato_id else None

    if not eh_parcela:
        if contrato or processo.parcela_numero:
            erros["contrato"] = f"Contrato e parcela só se informam em processos do tipo {PARCELAS_DE_CONTRATO}."
        return erros

    if not contrato:
        erros["contrato"] = "Informe o contrato desta parcela."
    if not processo.parcela_numero:
        erros["parcela_numero"] = "Informe o número da parcela."
    if erros:
        return erros

    if processo.credor_id and processo.credor_id != contrato.credor_id:
        erros["credor"] = f"O credor deve ser o contratado do {contrato.numero} ({contrato.credor.nome})."

    if contrato.quantidade_parcelas and processo.parcela_numero > contrato.quantidade_parcelas:
        erros["parcela_numero"] = (
            f"O {contrato.numero} prevê {contrato.quantidade_parcelas} parcela(s); "
            f"a parcela {processo.parcela_numero} não existe."
        )

    outros = contrato.processos_validos()
    if processo.pk:
        outros = outros.exclude(pk=processo.pk)
    if outros.filter(parcela_numero=processo.parcela_numero).exists():
        erros["parcela_numero"] = (
            f"A parcela {processo.parcela_numero} do {contrato.numero} já está em outro processo."
        )

    comprometido = outros.aggregate(t=Sum("valor_bruto"))["t"] or Decimal(0)
    valor = processo.valor_bruto or Decimal(0)
    if comprometido + valor > contrato.valor_total:
        disponivel = contrato.valor_total - comprometido
        erros["contrato"] = (
            f"A soma das parcelas passa do valor total do {contrato.numero} "
            f"(R$ {contrato.valor_total:,.2f}); saldo disponível: R$ {disponivel:,.2f}. "
            "Se houve aditivo, atualize o valor total no cadastro do contrato."
        ).replace(",", "X").replace(".", ",").replace("X", ".")
    return erros
