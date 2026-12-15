"""Modelos auxiliares de auditoria, contingência e registros do fluxo."""

from django.contrib.auth.models import User
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Sum
from django.db.models.signals import post_delete, pre_save
from django.dispatch import receiver
from simple_history.models import HistoricalRecords

from commons.shared.file_validators import validar_arquivo_seguro
from commons.shared.storage_utils import _delete_file
from commons.workflow.models import ObjetoComWorkflow


class PendenciaProcessual(ObjetoComWorkflow):
    """Pendência operacional ou documental atrelada ao processo (``workflows/pendencia.yaml``).

    Nasce A RESOLVER e termina resolvida ou dispensada, sempre pelo motor; nunca é apagada.
    """

    WORKFLOW = "pendencia"
    INICIAR_AO_CRIAR = True

    processo = models.ForeignKey("pagamentos.Processo", on_delete=models.CASCADE, related_name="pendencias")
    tipo = models.ForeignKey("pagamentos.TiposPendencia", on_delete=models.PROTECT)
    descricao = models.CharField(max_length=200, blank=True, null=True)
    history = HistoricalRecords()
    def __str__(self):
        return f"PENDÊNCIA: {self.tipo} - {self.descricao}"



class ContingenciaProcessual(ObjetoComWorkflow):
    """Correção formal de um registro fora do fluxo normal (``workflows/contingencia.yaml``).

    ``alvo`` é o registro corrigido (processo ou diária); ``processo`` é o processo afetado (o próprio
    alvo, ou o processo da diária; vazio para diária ainda sem processo). Pareceres e aprovadores são
    as transições ``aprovar_*`` na trilha do motor (``TransicaoRegistro``).
    """

    WORKFLOW = "contingencia"

    processo = models.ForeignKey(
        "pagamentos.Processo", on_delete=models.CASCADE, related_name="contingencias", null=True, blank=True,
    )
    content_type = models.ForeignKey(ContentType, on_delete=models.PROTECT)
    object_id = models.PositiveBigIntegerField()
    alvo = GenericForeignKey("content_type", "object_id")
    # Contingência que ajusta um valor a receber (devedor, valor, natureza...) do processo.
    valor_a_receber = models.ForeignKey(
        "valores_receber.ValorAReceber", on_delete=models.PROTECT, null=True, blank=True,
        related_name="contingencias",
    )
    solicitante = models.ForeignKey(User, on_delete=models.PROTECT, related_name="contingencias_solicitadas")
    data_solicitacao = models.DateTimeField(auto_now_add=True)
    justificativa = models.TextField(help_text="Motivo detalhado para a quebra de fluxo/retificação.")
    dados_propostos = models.JSONField(
        default=dict, blank=True,
        help_text="Campos do alvo a alterar e seus novos valores (ex.: {'credor_id': 5}).",
    )
    dados_anteriores = models.JSONField(
        default=dict, blank=True, help_text="Valores dos mesmos campos quando a contingência foi aberta.",
    )
    liberar_edicao = models.BooleanField(
        "Liberar edição do processo após a aprovação", default=False,
        help_text="Aprovada, a contingência libera o processo para correção nas telas normais até ser encerrada.",
    )
    history = HistoricalRecords()

    class Meta:
        verbose_name = "Contingência"
        verbose_name_plural = "Contingências"
        ordering = ["-data_solicitacao"]
        indexes = [models.Index(fields=["content_type", "object_id"])]

    def __str__(self):
        return f"Contingência #{self.pk} - {self.alvo_rotulo} [{self.rotulo_estado}]"

    @property
    def alvo_rotulo(self) -> str:
        """Ex.: "Processo #12", "Diária #7"."""
        if not self.content_type_id:
            return ""
        nome = str(self.content_type.model_class()._meta.verbose_name).capitalize()
        return f"{nome} #{self.object_id}"

    @property
    def pareceres(self):
        """Aprovações e rejeição registradas na trilha, em ordem: ``TransicaoRegistro`` com usuário e parecer."""
        from commons.workflow.models import TransicaoRegistro

        transicoes = self.workflow.definicao.transicoes
        registros = list(TransicaoRegistro.do_objeto(self).exclude(transicao__startswith="__").select_related("usuario"))
        for r in registros:
            r.rotulo = transicoes[r.transicao].rotulo if r.transicao in transicoes else r.transicao
        return registros



class RegistroAcessoArquivoProcessual(models.Model):
    """Log de acesso a arquivos para auditoria e rastreabilidade."""
    usuario = models.ForeignKey(User, on_delete=models.PROTECT, null=True)
    nome_arquivo = models.CharField(max_length=500)
    data_acesso = models.DateTimeField(auto_now_add=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    history = HistoricalRecords()
    class Meta:
        verbose_name = "Registro de Acesso a Arquivo"
        verbose_name_plural = "Registros de Acesso a Arquivos"
        ordering = ["-data_acesso"]
    def __str__(self):
        return f"{self.usuario} acessou {self.nome_arquivo}"



class DevolucaoProcessual(models.Model):
    """Recebimento de um valor a receber: dinheiro que voltou ao conselho, com comprovante.

    Todo recebimento pertence a um ``valores_receber.ValorAReceber`` (que diz quem devolve e por quê)
    e fica também no processo de origem, onde reduz o ``valor_efetivo``. Criado só pelo serviço
    ``apps.valores_receber.services.registrar_recebimento``.
    """

    FORMA_DEPOSITO = "deposito"
    FORMA_COMPENSACAO = "compensacao"
    FORMA_DESCONTO_FOLHA = "desconto_folha"
    FORMA_CHOICES = [
        (FORMA_DEPOSITO, "Depósito, transferência ou GRU"),
        (FORMA_COMPENSACAO, "Compensação em pagamento ao mesmo credor"),
        (FORMA_DESCONTO_FOLHA, "Desconto em folha (com autorização do servidor)"),
    ]

    valor_a_receber = models.ForeignKey(
        "valores_receber.ValorAReceber", on_delete=models.PROTECT, related_name="recebimentos",
        verbose_name="Valor a receber",
    )
    processo = models.ForeignKey("pagamentos.Processo", on_delete=models.CASCADE, related_name="devolucoes")
    valor_devolvido = models.DecimalField(max_digits=15, decimal_places=2, validators=[MinValueValidator(0.01)])
    data_devolucao = models.DateField()
    forma = models.CharField("Forma de recebimento", max_length=20, choices=FORMA_CHOICES, default=FORMA_DEPOSITO)
    # Compensação: o processo de pagamento ao mesmo credor em que o valor foi abatido.
    processo_compensacao = models.ForeignKey(
        "pagamentos.Processo", on_delete=models.PROTECT, null=True, blank=True,
        related_name="compensacoes_recebidas", verbose_name="Processo da compensação",
    )
    motivo = models.TextField()
    comprovante = models.FileField(
        upload_to="devolucoes/",
        validators=[validar_arquivo_seguro],
        help_text="Comprovante de depósito/GRU, do abatimento ou do contracheque",
    )
    registrado_por = models.ForeignKey(User, on_delete=models.PROTECT, null=True, blank=True,
                                       related_name="recebimentos_registrados")
    criado_em = models.DateTimeField(auto_now_add=True)
    history = HistoricalRecords()
    class Meta:
        verbose_name = "Recebimento (devolução)"
        verbose_name_plural = "Recebimentos (devoluções)"
        ordering = ["-data_devolucao"]
    def clean(self):
        """Valida que devolução não excede valor líquido do processo."""
        if self.processo_id:
            total_devolvido = self.processo.devolucoes.exclude(pk=self.pk).aggregate(t=Sum("valor_devolvido"))["t"] or 0
            total_com_esta = total_devolvido + self.valor_devolvido
            if total_com_esta > self.processo.valor_liquido:
                raise ValidationError(
                    f"Total de devoluções ({total_com_esta}) não pode exceder valor líquido ({self.processo.valor_liquido})."
                )
    def __str__(self):
        return f"Devolução de R$ {self.valor_devolvido} - Processo {self.processo}"


class CancelamentoProcessual(models.Model):
    """Registro formal de um cancelamento: o que foi cancelado (qualquer objeto) e em que processo.

    O alvo é genérico (processo, diária, reembolso, jeton, auxílio, suprimento ou outro objeto com
    workflow). A transição ``cancelar`` do workflow do alvo fica na trilha do motor; este registro
    guarda o vínculo com o processo, que some do alvo quando a verba é desvinculada antes do pagamento.
    """

    # Opcional: verbas canceladas antes do vínculo (RASCUNHO/SOLICITADA/APROVADA) não têm processo.
    processo = models.ForeignKey(
        "pagamentos.Processo",
        on_delete=models.PROTECT,
        related_name="cancelamentos",
        null=True,
        blank=True,
    )
    content_type = models.ForeignKey(ContentType, on_delete=models.PROTECT)
    object_id = models.PositiveBigIntegerField()
    alvo = GenericForeignKey("content_type", "object_id")
    justificativa = models.TextField("Justificativa")
    registrado_por = models.ForeignKey(User, on_delete=models.PROTECT, related_name="cancelamentos_registrados")
    criado_em = models.DateTimeField(auto_now_add=True)
    history = HistoricalRecords()

    class Meta:
        verbose_name = "Cancelamento"
        verbose_name_plural = "Cancelamentos"
        ordering = ["-criado_em"]
        indexes = [models.Index(fields=["content_type", "object_id"])]

    @classmethod
    def registrar(cls, alvo, *, processo, justificativa: str, usuario):
        return cls.objects.create(
            processo=processo, content_type=ContentType.objects.get_for_model(alvo), object_id=alvo.pk,
            justificativa=justificativa.strip(), registrado_por=usuario,
        )

    @classmethod
    def do_objeto(cls, obj):
        """Cancelamentos registrados para ``obj``."""
        return cls.objects.filter(content_type=ContentType.objects.get_for_model(obj), object_id=obj.pk)

    @property
    def tipo_rotulo(self) -> str:
        """Nome do tipo do objeto cancelado (ex.: "Diária", "Processo")."""
        return str(self.content_type.model_class()._meta.verbose_name).capitalize() if self.content_type_id else ""

    def __str__(self):
        return f"Cancelamento #{self.pk} - {self.tipo_rotulo} - Processo {self.processo_id}"



class AssinaturaEletronica(models.Model):
    """Metadados de integração com assinatura eletrônica via Autentique."""
    STATUS_CHOICES = [
        ("RASCUNHO", "Rascunho"),
        ("PENDENTE", "Pendente"),
        ("ASSINADO", "Assinado"),
        ("REJEITADO", "Rejeitado"),
        ("ERRO", "Erro"),
    ]
    content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE)
    object_id = models.PositiveIntegerField()
    entidade_relacionada = GenericForeignKey("content_type", "object_id")
    criador = models.ForeignKey(User, on_delete=models.PROTECT, related_name="assinaturas_criadas")
    tipo_documento = models.CharField("Tipo do Documento", max_length=50, help_text="Ex: SCD, PCD, AUTORIZACAO")
    autentique_id = models.CharField("ID Autentique", max_length=100, unique=True, null=True, blank=True)
    autentique_url = models.URLField("URL para Assinatura", max_length=500, blank=True, default="")
    dados_signatarios = models.JSONField("Dados dos Signatários", default=dict, blank=True, null=True)
    status = models.CharField("Status", max_length=20, choices=STATUS_CHOICES, default="RASCUNHO")
    arquivo = models.FileField("Arquivo (Rascunho)", upload_to="assinaturas_rascunho/", null=True, blank=True)
    arquivo_assinado = models.FileField("Arquivo Assinado", upload_to="documentos_assinados/", null=True, blank=True)
    criado_em = models.DateTimeField(auto_now_add=True)
    history = HistoricalRecords()
    class Meta:
        ordering = ["-criado_em"]
    def __str__(self):
        return f"{self.tipo_documento} - {self.autentique_id} ({self.status})"


# ==============================================================================
# FILE LIFECYCLE SIGNALS – devolucao, assinatura e proceso consolidado
# ==============================================================================

@receiver(post_delete, sender=DevolucaoProcessual)
def auto_delete_file_on_delete_devolucao(sender, instance, **kwargs):
    """Remove arquivo físico ao excluir devolução processual."""
    _delete_file(instance.comprovante)


@receiver(pre_save, sender=DevolucaoProcessual)
def cleanup_old_file_on_save_devolucao(sender, instance, **kwargs):
    """Apaga arquivo antigo ao substituir comprovante da devolução."""
    if not instance.pk:
        return
    try:
        old = sender.objects.get(pk=instance.pk)
    except sender.DoesNotExist:
        return
    if old.comprovante and old.comprovante.name and old.comprovante.name != instance.comprovante.name:
        _delete_file(old.comprovante)


@receiver(post_delete, sender=AssinaturaEletronica)
def auto_delete_file_on_delete_assinatura(sender, instance, **kwargs):
    """Remove arquivos físicos (rascunho e assinado) ao excluir assinatura eletrônica."""
    _delete_file(instance.arquivo)
    _delete_file(instance.arquivo_assinado)


@receiver(pre_save, sender=AssinaturaEletronica)
def cleanup_old_files_on_save_assinatura(sender, instance, **kwargs):
    """Apaga arquivos antigos ao substituir versões de assinatura."""
    if not instance.pk:
        return
    try:
        old = sender.objects.get(pk=instance.pk)
    except sender.DoesNotExist:
        return
    
    # Limpeza de arquivo rascunho
    if old.arquivo and old.arquivo.name and old.arquivo.name != instance.arquivo.name:
        _delete_file(old.arquivo)
    
    # Limpeza de arquivo assinado
    if old.arquivo_assinado and old.arquivo_assinado.name and old.arquivo_assinado.name != instance.arquivo_assinado.name:
        _delete_file(old.arquivo_assinado)
