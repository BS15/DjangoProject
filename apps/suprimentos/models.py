"""Modelos de suprimento de fundos, despesas e documentos associados.

Este módulo define modelos para controle de suprimentos de fundos, despesas, documentos e ciclo de prestação de contas.
"""

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models.signals import post_delete, pre_save
from django.dispatch import receiver
from simple_history.models import HistoricalRecords

from commons.shared.file_validators import validar_arquivo_seguro
from commons.shared.models import DocumentoBase
from commons.shared.processo_guards import is_processo_selado as _is_processo_selado
from commons.shared.storage_utils import _delete_file, caminho_documento
from commons.workflow.models import DominioSeladoQuerySet, ObjetoComWorkflow

# Unificado em commons/workflow (Fase 4): bloqueia mutação em massa e mudança de estado fora do motor.
SealedMutationQuerySet = DominioSeladoQuerySet


class SuprimentoDeFundos(ObjetoComWorkflow):
    """Concessão de suprimento com controle de saldo e prestação de contas.

    Ciclo de vida no workflow ``suprimento_fundos`` (``workflows/suprimento_fundos.yaml``): o estado
    só muda por ``transicionar``; suprimento novo salvo sem estado nasce no estado inicial.
    """

    WORKFLOW = "suprimento_fundos"
    INICIAR_AO_CRIAR = True

    processo = models.ForeignKey('pagamentos.Processo', on_delete=models.CASCADE, related_name='suprimentos', null=True,
                                 blank=True)
    suprido = models.ForeignKey('cadastros.Credor', on_delete=models.PROTECT, limit_choices_to={'tipo': 'PF'},
                                verbose_name="Suprido")

    # Valores Iniciais
    valor_liquido = models.DecimalField("Valor do Numerário Liberado (R$)", max_digits=10, decimal_places=2, validators=[MinValueValidator(0)])
    taxa_saque = models.DecimalField("Valor da Taxa de Saque (R$)", max_digits=5, decimal_places=2, default=0.00, validators=[MinValueValidator(0)])

    # Período
    lotacao = models.CharField("Lotação", max_length=200, blank=True, null=True)
    inicio_periodo = models.DateField("Período Inicial (De)")
    fim_periodo = models.DateField("Período Final (Até)")
    data_recibo = models.DateField("Data de Carga na Conta", blank=True, null=True)

    # Fechamento (Preenchido ao encerrar o mês)
    data_devolucao_saldo = models.DateField("Data de Devolução de Saldo Remanescente", blank=True, null=True)
    valor_devolvido = models.DecimalField("Valor Devolvido (R$)", max_digits=10, decimal_places=2, blank=True,
                                          null=True, validators=[MinValueValidator(0)])

    _CAMPOS_SENSIVEIS_POS_PAGAMENTO = {
        "suprido_id",
        "valor_liquido",
        "taxa_saque",
        "lotacao",
        "inicio_periodo",
        "fim_periodo",
        "data_recibo",
        "data_devolucao_saldo",
        "valor_devolvido",
        "processo_id",
    }
    objects = SealedMutationQuerySet.as_manager()

    # --- MÁGICA: Propriedades Calculadas Dinamicamente ---
    @property
    def valor_apresentado(self):
        """Soma de todas as despesas lançadas pelo suprido, glosadas ou não."""
        return sum(despesa.valor for despesa in self.despesas.all())

    @property
    def valor_glosado(self):
        """Soma das despesas glosadas na revisão (não aceitas: o valor volta ao saldo a recolher)."""
        return sum(despesa.valor for despesa in self.despesas.all() if despesa.glosada)

    @property
    def valor_gasto(self):
        """Despesas aceitas: as lançadas menos as glosadas na revisão."""
        return sum(despesa.valor for despesa in self.despesas.all() if not despesa.glosada)

    @property
    def saldo_remanescente(self):
        """Valor a recolher: numerário liberado menos as despesas aceitas (as glosas entram aqui)."""
        return self.valor_liquido - self.valor_gasto

    def __str__(self):
        return f"Suprimento: {self.suprido} - Valor: R$ {self.valor_liquido}"

    history = HistoricalRecords()

    def clean(self):
        """Valida que fim_periodo é posterior ou igual a inicio_periodo."""
        errors = {}
        
        if self.fim_periodo and self.inicio_periodo and self.fim_periodo < self.inicio_periodo:
            errors['fim_periodo'] = 'Data final do período não pode ser anterior ao início.'
        
        if self.data_devolucao_saldo and self.data_recibo and self.data_devolucao_saldo < self.data_recibo:
            errors['data_devolucao_saldo'] = 'Data de devolução não pode ser anterior à data de carga na conta.'
        
        if errors:
            raise DjangoValidationError(errors)

    def _enforce_domain_seal(self, update_fields=None):
        """Bloqueia alterações em campos sensíveis quando o processo está pós-pagamento."""
        if getattr(self, '_bypass_domain_seal', False):
            return

        if not self.pk:
            if _is_processo_selado(self.processo):
                raise DjangoValidationError(
                    {
                        "processo": (
                            "Cadastro bloqueado: não é permitido vincular suprimento "
                            "a processo em estágio pós-pagamento. "
                            "Use fluxo de contingência aprovado para ajustes."
                        )
                    }
                )
            return

        original = type(self).objects.get(pk=self.pk)
        processo_original = original.processo
        processo_atual = self.processo
        if not (_is_processo_selado(processo_atual) or _is_processo_selado(processo_original)):
            return

        campos_sensiveis = self._CAMPOS_SENSIVEIS_POS_PAGAMENTO
        campos_avaliados = set(update_fields) & campos_sensiveis if update_fields is not None else campos_sensiveis
        alterados = [campo for campo in campos_avaliados if getattr(self, campo) != getattr(original, campo)]

        if alterados:
            raise DjangoValidationError(
                {
                    "status": (
                        "Mutação direta bloqueada: suprimento vinculado a processo em estágio pós-pagamento. "
                        "Use fluxo de contingência aprovado para ajustes."
                    )
                }
            )

    def save(self, *args, **kwargs):
        """Aplica domain seal, valida e persiste o suprimento."""
        self._enforce_domain_seal(update_fields=kwargs.get("update_fields"))
        self.full_clean()
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        """Bloqueia exclusão de suprimento vinculado a processo pós-pagamento."""
        if _is_processo_selado(self.processo):
            raise DjangoValidationError(
                {
                    "status": (
                        "Exclusão bloqueada: suprimento vinculado a processo em estágio pós-pagamento. "
                        "Use fluxo de contingência aprovado para ajustes."
                    )
                }
            )
        self._enforce_domain_seal()
        return super().delete(*args, **kwargs)

    class Meta:
        permissions = [
            ("acesso_backoffice", "Acesso ao backoffice de suprimentos"),
            ("pode_gerenciar_concessao_suprimento", "Pode gerenciar concessão de suprimento de fundos"),
            ("pode_adicionar_despesas_suprimento", "Pode adicionar despesas de suprimento"),
            ("pode_encerrar_suprimento", "Pode encerrar suprimento"),
            ("pode_gerir_prestacao_contas_suprimento", "Pode gerir prestação de contas de suprimento"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(fim_periodo__gte=models.F("inicio_periodo")),
                name="suprimento_periodo_valido_chk",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(data_devolucao_saldo__isnull=True)
                    | models.Q(data_recibo__isnull=True)
                    | models.Q(data_devolucao_saldo__gte=models.F("data_recibo"))
                ),
                name="suprimento_devolucao_gte_recibo_chk",
            ),
            models.CheckConstraint(
                condition=models.Q(valor_liquido__gte=0),
                name="suprimento_valor_liquido_nao_negativo_chk",
            ),
            models.CheckConstraint(
                condition=models.Q(taxa_saque__gte=0),
                name="suprimento_taxa_saque_nao_negativa_chk",
            ),
            models.CheckConstraint(
                condition=models.Q(valor_devolvido__isnull=True) | models.Q(valor_devolvido__gte=0),
                name="suprimento_valor_devolvido_nao_negativo_chk",
            ),
        ]


class DespesaSuprimento(models.Model):
    """Despesa individual registrada dentro de um suprimento de fundos."""

    suprimento = models.ForeignKey('SuprimentoDeFundos', on_delete=models.CASCADE, related_name='despesas')
    data = models.DateField("Data da Compra")
    estabelecimento = models.CharField("Estabelecimento (Credor)", max_length=150)
    cnpj_cpf = models.CharField("CNPJ/CPF", max_length=20, blank=True, null=True)
    detalhamento = models.CharField("Material/Serviço Adquirido", max_length=255)
    nota_fiscal = models.CharField("Nº Nota Fiscal/Cupom", max_length=50)
    valor = models.DecimalField("Valor Pago (R$)", max_digits=10, decimal_places=2, validators=[MinValueValidator(0)])

    # NOVO CAMPO: O arquivo único contendo Solicitação + Nota Fiscal
    arquivo = models.FileField("Arquivo Único (Solicitação + NF)", upload_to=caminho_documento, blank=True, null=True, validators=[validar_arquivo_seguro])

    # Glosa na revisão da prestação: a despesa continua registrada, mas não é aceita e o valor passa a
    # compor o que o suprido recolhe. Depois do envio o suprido não altera despesas; quem corrige é o revisor.
    glosada = models.BooleanField("Glosada", default=False)
    motivo_glosa = models.TextField("Motivo da glosa", blank=True, default="")
    glosada_em = models.DateTimeField(null=True, blank=True)
    glosada_por = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name='despesas_suprimento_glosadas',
    )

    def __str__(self):
        return f"{self.data} - {self.estabelecimento} - R$ {self.valor}"

    @property
    def alertas_revisao(self) -> list[str]:
        """Avisos para quem revisa a prestação; quem decide (glosar ou devolver) é o analista.

        Regra decidida em 08/12/2026: o sistema aponta o que consegue detectar (estabelecimento com CPF,
        valor acima do limite por despesa da instalação, SUPRIMENTOS_LIMITE_POR_DESPESA, e data fora do
        período entre o recebimento do numerário e o fim da aplicação) e não bloqueia.
        Em nome de quem a nota foi emitida (órgão ou suprido) não é campo da despesa: o revisor confere no PDF.
        """
        from decimal import Decimal, InvalidOperation

        from django.conf import settings

        alertas = []
        digitos = "".join(c for c in (self.cnpj_cpf or "") if c.isdigit())
        if len(digitos) == 11:
            alertas.append("Estabelecimento identificado por CPF (pessoa física): confira se a despesa é admitida.")
        try:
            limite = Decimal(str(getattr(settings, "SUPRIMENTOS_LIMITE_POR_DESPESA", "") or "0"))
        except InvalidOperation:
            limite = Decimal(0)
        if limite > 0 and self.valor is not None and self.valor > limite:
            limite_fmt = f"{limite:.2f}".replace(".", ",")
            alertas.append(f"Valor acima do limite por despesa (R$ {limite_fmt}).")
        # A nota não pode ser anterior ao recebimento do numerário nem posterior ao fim do período de aplicação.
        suprimento = self.suprimento if self.suprimento_id else None
        if suprimento is not None and self.data:
            datas_iniciais = [d for d in (suprimento.data_recibo, suprimento.inicio_periodo) if d]
            inicio = max(datas_iniciais) if datas_iniciais else None
            if inicio and self.data < inicio:
                alertas.append(f"Data anterior ao recebimento do numerário/início da aplicação ({inicio:%d/%m/%Y}).")
            if suprimento.fim_periodo and self.data > suprimento.fim_periodo:
                alertas.append(f"Data posterior ao fim do período de aplicação ({suprimento.fim_periodo:%d/%m/%Y}).")
        return alertas

    history = HistoricalRecords()
    objects = SealedMutationQuerySet.as_manager()

    _CAMPOS_SENSIVEIS_POS_PAGAMENTO = {
        "suprimento_id",
        "data",
        "estabelecimento",
        "cnpj_cpf",
        "detalhamento",
        "nota_fiscal",
        "valor",
        "arquivo",
    }

    def _processo_referencia(self):
        """Processo que sela a despesa.

        O processo do suprimento é pago antes da aplicação (crédito no cartão do suprido): enquanto
        o suprimento está em estado com a etiqueta ``aceita_despesas``, a prestação de contas está
        em curso e as despesas não são seladas pelo pagamento. Fora dele, vale o selo do processo.
        """
        from apps.suprimentos.fluxo import ACEITA_DESPESAS, tem_etiqueta

        if not self.suprimento_id:
            return None
        suprimento = self.suprimento
        if tem_etiqueta(suprimento, ACEITA_DESPESAS):
            return None
        return suprimento.processo

    def _enforce_domain_seal(self, update_fields=None):
        """Bloqueia alterações em campos sensíveis quando o processo está pós-pagamento."""
        if getattr(self, '_bypass_domain_seal', False):
            return

        processo_atual = self._processo_referencia()

        if not self.pk:
            if _is_processo_selado(processo_atual):
                raise DjangoValidationError(
                    {
                        "suprimento": (
                            "Cadastro bloqueado: não é permitido adicionar despesa "
                            "a suprimento vinculado a processo em estágio pós-pagamento. "
                            "Use fluxo de contingência aprovado para ajustes."
                        )
                    }
                )
            return

        original = type(self).objects.get(pk=self.pk)
        processo_original = original._processo_referencia()
        if not (_is_processo_selado(processo_atual) or _is_processo_selado(processo_original)):
            return

        campos_sensiveis = self._CAMPOS_SENSIVEIS_POS_PAGAMENTO
        campos_avaliados = set(update_fields) & campos_sensiveis if update_fields is not None else campos_sensiveis
        alterados = [campo for campo in campos_avaliados if getattr(self, campo) != getattr(original, campo)]

        if alterados:
            raise DjangoValidationError(
                {
                    "status": (
                        "Mutação direta bloqueada: despesa vinculada a processo em estágio pós-pagamento. "
                        "Use fluxo de contingência aprovado para ajustes."
                    )
                }
            )

    def save(self, *args, **kwargs):
        """Aplica domain seal, valida e persiste a despesa."""
        self._enforce_domain_seal(update_fields=kwargs.get("update_fields"))
        self.full_clean()
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        """Bloqueia exclusão de despesa vinculada a processo pós-pagamento."""
        if _is_processo_selado(self._processo_referencia()):
            raise DjangoValidationError(
                {
                    "status": (
                        "Exclusão bloqueada: despesa vinculada a processo em estágio pós-pagamento. "
                        "Use fluxo de contingência aprovado para ajustes."
                    )
                }
            )
        self._enforce_domain_seal()
        return super().delete(*args, **kwargs)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(valor__gte=0),
                name="despesa_valor_nao_negativo_chk",
            ),
        ]


class DocumentoSuprimentoDeFundos(DocumentoBase):
    """Documento geral vinculado ao suprimento (fora das despesas)."""

    suprimento = models.ForeignKey('SuprimentoDeFundos', on_delete=models.CASCADE, related_name='documentos')
    history = HistoricalRecords()


# ==============================================================================
# FILE LIFECYCLE SIGNALS – suprimento documents
# ==============================================================================

@receiver(post_delete, sender=DespesaSuprimento)
def auto_delete_file_on_delete_despesasuprimento(sender, instance, **kwargs):
    """Remove arquivo físico ao excluir despesa de suprimento."""
    _delete_file(instance.arquivo)


@receiver(pre_save, sender=DespesaSuprimento)
def cleanup_old_file_on_save_despesasuprimento(sender, instance, **kwargs):
    """Apaga arquivo antigo ao substituir anexo da despesa."""
    if not instance.pk:
        return
    try:
        old = sender.objects.get(pk=instance.pk)
    except sender.DoesNotExist:
        return
    if old.arquivo and old.arquivo.name and old.arquivo.name != instance.arquivo.name:
        _delete_file(old.arquivo)


@receiver(post_delete, sender=DocumentoSuprimentoDeFundos)
def auto_delete_file_on_delete_docsuprimento(sender, instance, **kwargs):
    """Remove arquivo físico ao excluir documento de suprimento."""
    _delete_file(instance.arquivo)


@receiver(pre_save, sender=DocumentoSuprimentoDeFundos)
def cleanup_old_file_on_save_docsuprimento(sender, instance, **kwargs):
    """Apaga arquivo antigo ao substituir anexo do documento de suprimento."""
    if not instance.pk:
        return
    try:
        old = sender.objects.get(pk=instance.pk)
    except sender.DoesNotExist:
        return
    if old.arquivo and old.arquivo.name and old.arquivo.name != instance.arquivo.name:
        _delete_file(old.arquivo)


class PrestacaoContasSuprimento(ObjetoComWorkflow):
    """Prestação de contas do suprimento de fundos com ciclo de submissão e revisão operacional.

    Ciclo de vida no workflow ``prestacao_suprimento`` (``workflows/prestacao_suprimento.yaml``):
    enviar, devolver para correção e aprovar são transições do motor.
    """

    WORKFLOW = "prestacao_suprimento"
    INICIAR_AO_CRIAR = True

    suprimento = models.OneToOneField(
        'SuprimentoDeFundos',
        on_delete=models.PROTECT,
        related_name='prestacao_contas',
    )

    # Campos preenchidos ao enviar a prestação
    comprovante_devolucao = models.FileField(
        "Comprovante de Devolução de Saldo",
        upload_to=caminho_documento,
        blank=True,
        null=True,
        validators=[validar_arquivo_seguro],
        help_text="Comprovante de depósito/GRU do saldo remanescente devolvido.",
    )
    data_devolucao = models.DateField("Data de Devolução do Saldo", blank=True, null=True)
    valor_devolucao = models.DecimalField(
        "Valor do comprovante de devolução", max_digits=10, decimal_places=2, null=True, blank=True,
        help_text="Saldo depositado no envio (o sistema registra o saldo do momento do envio).",
    )
    termo_fidedignidade_assinado = models.BooleanField(
        "Termo de fidedignidade assinado",
        default=False,
    )

    submetido_em = models.DateTimeField(null=True, blank=True)
    submetido_por = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='prestacoes_suprimento_submetidas',
    )

    # Última devolução para correção (ENVIADA → ABERTA): o suprido vê o motivo no hub.
    motivo_devolucao = models.TextField("Motivo da devolução para correção", blank=True, default="")
    devolvido_em = models.DateTimeField(null=True, blank=True)
    devolvido_por = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='prestacoes_suprimento_devolvidas',
    )

    criado_em = models.DateTimeField(auto_now_add=True)
    encerrado_em = models.DateTimeField(null=True, blank=True)
    encerrado_por = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='prestacoes_suprimento_encerradas',
    )

    history = HistoricalRecords()

    def __str__(self):
        return f"Prestação #{self.pk} - Suprimento #{self.suprimento_id} [{self.rotulo_estado}]"

    @property
    def aberta(self) -> bool:
        """Com o suprido (etiqueta ``aceita_despesas``): antes do 1º envio ou devolvida para correção."""
        from apps.suprimentos.fluxo import ACEITA_DESPESAS, tem_etiqueta

        return tem_etiqueta(self, ACEITA_DESPESAS)

    @property
    def ja_enviada(self) -> bool:
        """Já foi enviada ao menos uma vez: daí em diante o suprido não lança nem altera despesas."""
        return self.submetido_em is not None

    @property
    def total_devolvido(self):
        """Soma comprovada: o depósito do envio mais os complementares (pedidos depois de glosas)."""
        from decimal import Decimal

        principal = Decimal(0)
        if self.comprovante_devolucao and self.comprovante_devolucao.name:
            principal = (self.valor_devolucao if self.valor_devolucao is not None
                         else self.suprimento.valor_liquido - self.suprimento.valor_apresentado)
        if not self.pk:
            return principal
        complementares = sum((a.valor or 0) for a in self.anexos_correcao.filter(tipo=AnexoCorrecaoSuprimento.DEVOLUCAO))
        return principal + complementares

    @property
    def valor_a_comprovar(self):
        """Quanto ainda falta comprovar de devolução (saldo + glosas − já depositado); nunca negativo."""
        from decimal import Decimal

        return max(Decimal(0), self.suprimento.saldo_remanescente - self.total_devolvido)


# ==============================================================================
# FILE LIFECYCLE SIGNALS – prestacao de contas suprimento
# ==============================================================================

@receiver(post_delete, sender=PrestacaoContasSuprimento)
def auto_delete_file_on_delete_prestacao_suprimento(sender, instance, **kwargs):
    """Remove comprovante físico ao excluir prestação de contas de suprimento."""
    _delete_file(instance.comprovante_devolucao)


@receiver(pre_save, sender=PrestacaoContasSuprimento)
def cleanup_old_file_on_save_prestacao_suprimento(sender, instance, **kwargs):
    """Apaga comprovante antigo ao substituir o arquivo da prestação."""
    if not instance.pk:
        return
    try:
        old = sender.objects.get(pk=instance.pk)
    except sender.DoesNotExist:
        return
    old_file = old.comprovante_devolucao
    new_file = instance.comprovante_devolucao
    if old_file and old_file.name and old_file.name != (new_file.name if new_file else None):
        _delete_file(old_file)


class AnexoCorrecaoSuprimento(models.Model):
    """O que o suprido acrescenta ao reenviar uma prestação devolvida: comprovante de devolução
    complementar (quando a glosa aumentou o valor a recolher) ou documento de correção (nota reemitida,
    declaração). Só acréscimo: as despesas enviadas não mudam."""

    DEVOLUCAO = "devolucao_complementar"
    DOCUMENTO = "documento_correcao"
    TIPOS = [(DEVOLUCAO, "Comprovante de devolução complementar"), (DOCUMENTO, "Documento de correção")]

    prestacao = models.ForeignKey(PrestacaoContasSuprimento, on_delete=models.CASCADE, related_name='anexos_correcao')
    tipo = models.CharField(max_length=30, choices=TIPOS)
    arquivo = models.FileField(upload_to=caminho_documento, validators=[validar_arquivo_seguro])
    valor = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True,
                                validators=[MinValueValidator(0)])
    data = models.DateField(null=True, blank=True)
    enviado_em = models.DateTimeField(auto_now_add=True)
    enviado_por = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name='anexos_correcao_suprimento')
    history = HistoricalRecords()

    class Meta:
        ordering = ["enviado_em", "pk"]

    def __str__(self):
        return f"{self.get_tipo_display()} — prestação #{self.prestacao_id}"


@receiver(post_delete, sender=AnexoCorrecaoSuprimento)
def auto_delete_file_on_delete_anexo_correcao_suprimento(sender, instance, **kwargs):
    """Remove o arquivo físico ao excluir o anexo de correção."""
    _delete_file(instance.arquivo)
