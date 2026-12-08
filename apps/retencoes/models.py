"""Modelos fiscais: notas, retenções e comprovantes de pagamento."""

import logging
from datetime import date

from django.contrib.auth.models import User
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from simple_history.models import HistoricalRecords

from commons.shared.field_validators import validar_cpf_cnpj
from commons.workflow.models import ObjetoComWorkflow

logger = logging.getLogger(__name__)


# --- MIGRADO DE credores.models ---
class DadosContribuinte(models.Model):
    """Identificação fiscal do órgão para filtros e integrações tributárias."""

    cnpj = models.CharField(max_length=14, validators=[validar_cpf_cnpj])
    razao_social = models.CharField(max_length=255)
    tipo_inscricao = models.IntegerField(default=1)
    history = HistoricalRecords(table_name='credores_historicaldadoscontribuinte')

    def __str__(self):
        return f"{self.razao_social} ({self.cnpj})"

    class Meta:
        verbose_name = "Dados do Contribuinte"
        verbose_name_plural = "Dados do Contribuinte"
        db_table = 'credores_dadoscontribuinte'


class CodigosImposto(models.Model):
    """Tabela de códigos tributários e metadados de competência/Reinf."""

    codigo = models.CharField(max_length=10, unique=True, null=True, blank=True)

    REGRA_COMPETENCIA_CHOICES = [
        ('emissao', 'Pela Data de Emissão da NF'),
        ('pagamento', 'Pela Data de Pagamento'),
    ]
    regra_competencia = models.CharField(
        max_length=15,
        choices=REGRA_COMPETENCIA_CHOICES,
        default='emissao'
    )

    aliquota = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    is_active = models.BooleanField(default=True)
    natureza_rendimento = models.CharField(
        max_length=5,
        blank=True,
        null=True,
        verbose_name="Natureza do Rendimento (EFD-Reinf)",
        help_text="Código de 5 dígitos (Tabela 01 do SPED). Ex: 15001, 17001. Mapeia o código de receita para o XML."
    )

    SERIE_REINF_CHOICES = [
        ('NONE', 'Não mapeado'),
        ('S2000', 'Série 2000 – Previdenciário (INSS)'),
        ('S4000', 'Série 4000 – Retenções Federais (IRRF/CSRF)'),
    ]
    serie_reinf = models.CharField(
        max_length=6,
        choices=SERIE_REINF_CHOICES,
        default='NONE',
        verbose_name="Série EFD-Reinf",
        help_text="Classifica o imposto para geração do XML EFD-Reinf: S2000 = INSS, S4000 = IR/CSLL/PIS/COFINS."
    )

    subtipo_pagamento = models.ForeignKey(
        'pagamentos.SubtiposPagamento',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        limit_choices_to={'tipo_pagamento__tipo_pagamento__iexact': 'IMPOSTOS'},
        verbose_name="Subtipo do recolhimento",
        help_text="Subtipo de IMPOSTOS dado ao processo de recolhimento deste código "
                  "(ex.: ISS - FLORIANÓPOLIS, INSS DE TERCEIROS, TRIBUTOS FEDERAIS). Vazio: segue a série da "
                  "EFD-Reinf (S2000 → INSS DE TERCEIROS, S4000 → TRIBUTOS FEDERAIS).",
    )

    credor_recolhimento = models.ForeignKey(
        'cadastros.Credor',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='+',
        verbose_name="Credor do recolhimento",
        help_text="Quem recebe a guia deste código (ex.: Receita Federal, a Prefeitura do município). "
                  "É o credor do processo de recolhimento. Vazio: o processo nasce com credor a definir.",
    )
    dia_vencimento_recolhimento = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(31)],
        verbose_name="Dia do vencimento da guia",
        help_text="Dia do mês seguinte à competência em que vence a guia deste código (ex.: 20 para "
                  "tributos federais e INSS; ISS conforme a lei do município). É o prazo legal: o "
                  "processo de recolhimento nasce com ele como vencimento e o painel avisa quando passa. "
                  "Vazio: sem prazo calculado.",
    )

    def __str__(self):
        return f"{self.codigo}"


class DocumentoFiscal(models.Model):
    """Nota fiscal vinculada ao processo com dados para ateste e retenção."""

    processo = models.ForeignKey('pagamentos.Processo', on_delete=models.CASCADE, related_name='notas_fiscais')
    nome_emitente = models.ForeignKey('cadastros.Credor', on_delete=models.PROTECT, blank=True, null=True)
    cnpj_emitente = models.CharField(max_length=20, blank=False, validators=[validar_cpf_cnpj])
    numero_nota_fiscal = models.CharField(max_length=50)
    content_type = models.ForeignKey(
        ContentType,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name="Tipo do Documento Vinculado",
    )
    object_id = models.PositiveIntegerField(null=True, blank=True, verbose_name="ID do Documento Vinculado")
    documento_vinculado = GenericForeignKey("content_type", "object_id")
    data_emissao = models.DateField()
    valor_bruto = models.DecimalField(max_digits=12, decimal_places=2, validators=[MinValueValidator(0.01)])
    valor_liquido = models.DecimalField(max_digits=12, decimal_places=2, validators=[MinValueValidator(0)])
    atestada = models.BooleanField(default=False)
    serie_nota_fiscal = models.CharField(
        max_length=10,
        blank=True,
        null=True,
        verbose_name="Série"
    )
    codigo_servico_inss = models.CharField(
        max_length=9,
        blank=True,
        null=True,
        verbose_name="Cód. Serviço INSS (Tabela 06 Reinf)"
    )
    is_rendimento_isento = models.BooleanField(
        "Rendimento Isento/Imune",
        default=False,
        help_text="Marque se o pagamento é para entidade imune ou isenta de tributação (sem retenção)."
    )
    tpIsencao = models.CharField(
        max_length=2,
        blank=True,
        null=True,
        verbose_name="Tipo de Isenção (Reinf)",
        help_text="Código do tipo de isenção conforme Tabela do SPED. Ex: '99' para outras isençõe/imunidades.",
        choices=[
            ('01', 'Imunidade'),
            ('02', 'Pessoa Jurídica isenta'),
            ('03', 'Rendimento isento'),
            ('99', 'Outras isençõe/imunidades'),
        ]
    )
    descIsencao = models.CharField(
        max_length=255,
        blank=True,
        null=True,
        verbose_name="Descrição da Isenção",
        help_text="Fundamentação legal ou descrição resumida da isenção/imunidade."
    )
    history = HistoricalRecords()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['processo', 'numero_nota_fiscal', 'serie_nota_fiscal'],
                name='unique_nf_por_processo',
                condition=models.Q(serie_nota_fiscal__isnull=False)
            ),
        ]

    def save(self, *args, **kwargs):
        """Sincroniza CNPJ e herda código de serviço padrão do emitente."""
        if self.nome_emitente:
            self.cnpj_emitente = self.nome_emitente.cpf_cnpj
        if not self.codigo_servico_inss and self.nome_emitente and self.nome_emitente.codigo_servico_padrao:
            self.codigo_servico_inss = self.nome_emitente.codigo_servico_padrao
        super().save(*args, **kwargs)
        if not kwargs.get("raw", False):
            LiquidacaoDocumentoFiscal.objects.get_or_create(documento_fiscal=self)

    def clean(self):
        """Valida integridade dos dados da nota antes de salvar."""
        from django.core.exceptions import ValidationError as DjangoValidationError
        errors = {}
        if self.valor_liquido and self.valor_bruto and self.valor_liquido > self.valor_bruto:
            errors['valor_liquido'] = 'Valor líquido não pode ser maior que o valor bruto.'
        
        if errors:
            raise DjangoValidationError(errors)

    def __str__(self):
        return f"NF {self.numero_nota_fiscal} - {self.nome_emitente}"

    @property
    def liquidacao_atual(self):
        """Retorna o registro de liquidação quando existente."""
        try:
            return self.liquidacao
        except LiquidacaoDocumentoFiscal.DoesNotExist as exc:
            logger.warning(
                "evento=liquidacao_inexistente_documento_fiscal documento_fiscal_id=%s erro=%s",
                self.pk,
                exc,
            )
            return None


class LiquidacaoDocumentoFiscal(models.Model):
    """Registro da etapa de liquidação e responsável fiscal da nota."""

    documento_fiscal = models.OneToOneField(
        'DocumentoFiscal',
        on_delete=models.CASCADE,
        related_name='liquidacao',
        verbose_name="Documento Fiscal",
    )
    fiscal_contrato = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        verbose_name="Fiscal do Contrato",
        related_name='liquidacoes_fiscalizadas',
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Liquidação da NF {self.documento_fiscal.numero_nota_fiscal}"


class RetencaoImposto(ObjetoComWorkflow):
    """Imposto retido em nota fiscal com cálculo automático de competência.

    Ciclo de vida em ``workflows/retencao_imposto.yaml``: nasce no estado inicial ao ser lançada e
    só muda de estado pelo motor (agrupar, registrar o recolhimento).
    """

    WORKFLOW = "retencao_imposto"
    INICIAR_AO_CRIAR = True

    nota_fiscal = models.ForeignKey('DocumentoFiscal', on_delete=models.CASCADE, related_name='retencoes')
    beneficiario = models.ForeignKey('cadastros.Credor', on_delete=models.PROTECT, blank=True, null=True, verbose_name="Beneficiário", related_name='retencoes')
    rendimento_tributavel = models.DecimalField("Base de Cálculo / Rend. Tributável", null=True, blank=True, max_digits=12, decimal_places=2, validators=[MinValueValidator(0)])
    data_pagamento = models.DateField(blank=True, null=True)
    codigo = models.ForeignKey('CodigosImposto', on_delete=models.PROTECT)
    valor = models.DecimalField("Valor Retido", max_digits=12, decimal_places=2, validators=[MinValueValidator(0)])
    processo_pagamento = models.ForeignKey(
        'pagamentos.Processo',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='impostos_recolhidos',
        verbose_name="Processo de Recolhimento",
        help_text="O Processo agrupado gerado para pagar esta retenção ao órgão arrecadador."
    )

    competencia = models.DateField(
        "Mês de Competência",
        help_text="Salvo internamente como YYYY-MM-01, exibido como MM/AAAA",
        blank=True,
        null=True
    )

    def save(self, *args, **kwargs):
        """Define competência mensal conforme regra do código e datas disponíveis."""
        if getattr(self, 'codigo', None) and getattr(self, 'nota_fiscal', None):
            data_base = None
            if self.codigo.regra_competencia == 'emissao':
                data_base = self.nota_fiscal.data_emissao

            elif self.codigo.regra_competencia == 'pagamento':
                data_base = self.data_pagamento or self.nota_fiscal.processo.data_pagamento
            if data_base:
                if isinstance(data_base, str):
                    import datetime
                    data_base = datetime.date.fromisoformat(data_base)
                self.competencia = date(data_base.year, data_base.month, 1)
        super().save(*args, **kwargs)

    history = HistoricalRecords()

    class Meta:
        # Permissões por ação do módulo de retenções (docs/governanca/catalogo_permissoes_grupos.md).
        permissions = [
            ("pode_visualizar_retencoes", "Pode consultar retenções, notas e recolhimentos"),
            ("pode_agrupar_retencoes", "Pode revisar e agrupar retenções em processo de recolhimento"),
            ("pode_registrar_recolhimento", "Pode anexar guia e comprovante do recolhimento de impostos"),
            ("pode_gerar_reinf", "Pode acessar o painel e gerar os lotes da EFD-Reinf"),
            ("pode_transmitir_reinf", "Pode transmitir os lotes da EFD-Reinf à Receita Federal"),
        ]

    def __str__(self):
        return f"{self.codigo} - R$ {self.valor}"


def _upload_documento_pagamento_imposto(instance, filename):
    """Legado: referenciado pelas migrações 0001/0002 (antigos FileFields do recolhimento)."""
    from commons.shared.storage_utils import _build_upload_path, _safe_filename
    competencia_str = instance.competencia.strftime("%Y-%m") if instance.competencia else "sem-competencia"
    return _build_upload_path("retencoes", "pagamentos_impostos", competencia_str, _safe_filename(filename))


class DocumentoPagamentoImposto(models.Model):
    """Recolhimento de imposto: um conjunto relação + guia + comprovante por código × competência.

    Regra de negócio (plano_correcao_retencoes.md, D3/D4): cada código de imposto em cada
    competência tem exatamente um recolhimento, pago por um único processo de IMPOSTOS.
    Os arquivos existem uma única vez, como ``DocumentoProcesso`` do processo de recolhimento;
    este registro apenas aponta para eles.
    """

    codigo_imposto = models.ForeignKey(
        'CodigosImposto',
        on_delete=models.PROTECT,
        related_name='recolhimentos',
        verbose_name="Código de Imposto",
    )
    competencia = models.DateField(
        "Mês de Competência",
        help_text="Normalizado internamente para o primeiro dia do mês (YYYY-MM-01).",
    )
    processo_recolhimento = models.OneToOneField(
        'pagamentos.Processo',
        on_delete=models.PROTECT,
        related_name='recolhimento_imposto',
        verbose_name="Processo de Recolhimento",
    )
    relatorio = models.ForeignKey(
        'pagamentos.DocumentoProcesso',
        on_delete=models.PROTECT,
        related_name='+',
        null=True,
        blank=True,
        verbose_name="Relação de Retenções",
    )
    guia = models.ForeignKey(
        'pagamentos.DocumentoProcesso',
        on_delete=models.PROTECT,
        related_name='+',
        null=True,
        blank=True,
        verbose_name="Guia de Recolhimento",
    )
    comprovante = models.ForeignKey(
        'pagamentos.DocumentoProcesso',
        on_delete=models.PROTECT,
        related_name='+',
        null=True,
        blank=True,
        verbose_name="Comprovante de Pagamento",
    )
    valor_guia = models.DecimalField(
        "Valor da guia",
        max_digits=15,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Total a pagar na guia: o imposto retido mais multa e juros, se a guia sair em atraso.",
    )
    vencimento_guia = models.DateField("Vencimento da guia", null=True, blank=True)
    comprovante_confirmado_em = models.DateTimeField(
        "Comprovante confirmado em",
        null=True,
        blank=True,
        help_text="O comprovante vem da baixa do processo (contas a pagar); o operador de retenções confirma.",
    )
    comprovante_confirmado_por = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='+',
        verbose_name="Comprovante confirmado por",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    history = HistoricalRecords()

    class Meta:
        verbose_name = "Recolhimento de Imposto"
        verbose_name_plural = "Recolhimentos de Imposto"
        constraints = [
            models.UniqueConstraint(
                fields=['codigo_imposto', 'competencia'],
                name='unique_recolhimento_por_codigo_competencia',
            )
        ]

    def save(self, *args, **kwargs):
        """Normaliza a competência para o primeiro dia do mês antes de salvar."""
        if self.competencia:
            self.competencia = date(self.competencia.year, self.competencia.month, 1)
        super().save(*args, **kwargs)

    def documentacao_completa(self) -> bool:
        """True quando relação, guia e comprovante (confirmado) estão no recolhimento."""
        return bool(self.relatorio_id and self.guia_id and self.comprovante_id and self.comprovante_confirmado_em)

    @property
    def guia_e_comprovante_anexados(self) -> bool:
        return bool(self.guia_id and self.comprovante_id)

    @property
    def prazo_legal(self):
        """Vencimento legal da guia: dia configurado no código, no mês seguinte à competência."""
        from apps.retencoes.services.impostos import prazo_legal_do_recolhimento

        return prazo_legal_do_recolhimento(self.codigo_imposto, self.competencia)

    @property
    def prazo_legal_vencido(self) -> bool:
        """Aviso (não bloqueio): o prazo legal passou e o recolhimento ainda não foi pago."""
        from django.utils import timezone

        prazo = self.prazo_legal
        return bool(prazo and not self.comprovante_id and timezone.localdate() > prazo)

    @property
    def total_retido(self):
        from decimal import Decimal

        return self.processo_recolhimento.impostos_recolhidos.aggregate(
            total=models.Sum("valor")
        )["total"] or Decimal(0)

    @property
    def encargos(self):
        """Multa e juros da guia: o que ela cobra além do imposto retido."""
        if self.valor_guia is None:
            return None
        return self.valor_guia - self.total_retido

    def __str__(self):
        competencia = self.competencia.strftime("%m/%Y") if self.competencia else "sem competência"
        return f"Recolhimento {self.codigo_imposto} – {competencia}"
