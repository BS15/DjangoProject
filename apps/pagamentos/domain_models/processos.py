"""Modelos de processos e reuniões do domínio de fluxo financeiro.

Este módulo define modelos para processos, reuniões de conselho e gerenciadores relacionados ao ciclo de vida dos processos financeiros.
"""

import uuid as uuid_lib
from datetime import datetime

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Sum
from django.db.models.signals import post_delete, pre_save
from django.dispatch import receiver
from django.utils import timezone
from simple_history.models import HistoricalRecords

from commons.shared.file_validators import validar_arquivo_seguro
from commons.shared.storage_utils import _delete_file
from commons.workflow.models import ObjetoComWorkflow, WorkflowQuerySet


class EstadoProcesso(models.TextChoices):
    """Códigos dos estados do processo, espelho de ``workflows/processo_pagamento.yaml``.

    O valor é o código gravado em ``Processo.estado``; o rótulo é o da definição. O estado só muda
    por transição do motor (``processo.transicionar("autorizar", usuario)``).
    """
    CANCELADO_ANULADO = "cancelado_anulado", "CANCELADO / ANULADO"
    A_EMPENHAR = "a_empenhar", "A EMPENHAR"
    AGUARDANDO_LIQUIDACAO = "aguardando_liquidacao", "AGUARDANDO LIQUIDAÇÃO"
    A_PAGAR_PENDENTE_AUTORIZACAO = "a_pagar_pendente_autorizacao", "A PAGAR - PENDENTE AUTORIZAÇÃO"
    A_PAGAR_ENVIADO_PARA_AUTORIZACAO = "a_pagar_enviado_autorizacao", "A PAGAR - ENVIADO PARA AUTORIZAÇÃO"
    A_PAGAR_AUTORIZADO = "a_pagar_autorizado", "A PAGAR - AUTORIZADO"
    LANCADO_AGUARDANDO_COMPROVANTE = "lancado_aguardando_comprovante", "LANÇADO - AGUARDANDO COMPROVANTE"
    PAGO_EM_CONFERENCIA = "pago_em_conferencia", "PAGO - EM CONFERÊNCIA"
    PAGO_A_CONTABILIZAR = "pago_a_contabilizar", "PAGO - A CONTABILIZAR"
    CONTABILIZADO_CONSELHO = "contabilizado_conselho", "CONTABILIZADO - PARA APRECIAÇÃO DE CONSELHO FISCAL"
    APROVADO_PENDENTE_ARQUIVAMENTO = "aprovado_pendente_arquivamento", "APROVADO - PENDENTE ARQUIVAMENTO"
    ARQUIVADO = "arquivado", "ARQUIVADO"


# Agrupamentos do fluxo PADRÃO (CRECI-SC), só como catálogo tipado para testes e dados fictícios.
# Regras de negócio não os usam: consultam a definição (``apps/pagamentos/fluxo.py``: ``selado``,
# ``etiquetas`` e origens/destinos de ações), para funcionar com qualquer workflow configurado.
ESTADOS_PROCESSO_CONTAS_A_PAGAR = (
    EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO,
    EstadoProcesso.A_PAGAR_ENVIADO_PARA_AUTORIZACAO,
    EstadoProcesso.A_PAGAR_AUTORIZADO,
    EstadoProcesso.LANCADO_AGUARDANDO_COMPROVANTE,
)

ESTADOS_PROCESSO_PAGOS = (
    EstadoProcesso.PAGO_EM_CONFERENCIA,
    EstadoProcesso.PAGO_A_CONTABILIZAR,
)

ESTADOS_PROCESSO_PAGOS_E_POSTERIORES = (
    *ESTADOS_PROCESSO_PAGOS,
    EstadoProcesso.CONTABILIZADO_CONSELHO,
    EstadoProcesso.APROVADO_PENDENTE_ARQUIVAMENTO,
    EstadoProcesso.ARQUIVADO,
)

ESTADOS_PROCESSO_PRE_AUTORIZACAO = (
    EstadoProcesso.A_EMPENHAR,
    EstadoProcesso.AGUARDANDO_LIQUIDACAO,
    EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO,
    EstadoProcesso.A_PAGAR_ENVIADO_PARA_AUTORIZACAO,
)


class StatusReuniaoConselho(models.TextChoices):
    """Estados da reunião de conselho fiscal."""
    AGENDADA = "AGENDADA", "Agendada/Em Montagem"
    EM_ANALISE = "EM_ANALISE", "Em Análise pelo Conselho"
    CONCLUIDA = "CONCLUIDA", "Concluída"



class ReuniaoConselhoFiscal(models.Model):
    """Reunião do conselho fiscal usada para análise em lote de processos."""
    numero = models.IntegerField("Número da Reunião", help_text="Ex: 16 para a 16ª Reunião")
    data_reuniao = models.DateField("Data da Reunião", null=True, blank=True)
    trimestre_referencia = models.CharField(
        "Trimestre/Ano de Referência",
        max_length=50,
        help_text="Ex: 1º Trimestre / 2026",
    )
    status = models.CharField(
        "Status",
        max_length=20,
        choices=StatusReuniaoConselho.choices,
        default=StatusReuniaoConselho.AGENDADA,
    )
    # Período apreciado: a pauta automática traz todos os processos pagos nele (nenhum fica de fora).
    periodo_inicio = models.DateField("Pagamentos de", null=True, blank=True)
    periodo_fim = models.DateField("Pagamentos até", null=True, blank=True)
    CRITERIO_IGUAL = "igual"
    CRITERIO_RISCO = "risco"
    CRITERIO_MANUAL = "manual"
    CRITERIO_CHOICES = [
        (CRITERIO_IGUAL, "Divisão igual (quantidade e valor equilibrados)"),
        (CRITERIO_RISCO, "Por risco (processos de maior risco espalhados primeiro)"),
        (CRITERIO_MANUAL, "Manual"),
    ]
    criterio_distribuicao = models.CharField(
        "Distribuição", max_length=20, choices=CRITERIO_CHOICES, default=CRITERIO_IGUAL,
    )
    concluida_em = models.DateTimeField(null=True, blank=True)
    concluida_por = models.ForeignKey(
        "auth.User", on_delete=models.PROTECT, null=True, blank=True, related_name="reunioes_conselho_concluidas",
    )
    # Modo de revisão aplicado na seleção (integral ou risco) e semente da amostra (reprodutível).
    modo_revisao = models.CharField("Modo de revisão", max_length=20, blank=True, default="")
    semente_amostra = models.BigIntegerField("Semente da amostra", null=True, blank=True)
    # Parecer assinado (ICP) devolvido pelo sistema de processos ou anexado à mão.
    parecer_numero = models.CharField("Nº do parecer", max_length=60, blank=True, default="")
    parecer_assinado = models.FileField(
        "Parecer assinado", upload_to="conselho/pareceres/%Y/", null=True, blank=True,
        validators=[validar_arquivo_seguro],
    )
    parecer_registrado_em = models.DateTimeField(null=True, blank=True)
    parecer_registrado_por = models.ForeignKey(
        "auth.User", on_delete=models.PROTECT, null=True, blank=True, related_name="pareceres_conselho_registrados",
    )

    class Meta:
        verbose_name = "Reunião do Conselho"
        verbose_name_plural = "Reuniões do Conselho"
        ordering = ["-numero"]
    def __str__(self):
        return f"{self.numero}ª Reunião - {self.trimestre_referencia}"



class GerenciadorProcesso(models.Manager.from_queryset(WorkflowQuerySet)):
    """Cria processos já iniciados no workflow e aceita os kwargs legados de empenho."""
    def create(self, *, estado=None, usuario=None, **kwargs):
        """Cria o processo no estado inicial (ou no estado de entrada ``estado``) e registra o início.

        Campos legados de empenho são delegados ao documento orçamentário.
        """
        numero_nota_empenho = kwargs.pop("n_nota_empenho", None)
        data_empenho = kwargs.pop("data_empenho", None)
        ano_exercicio = kwargs.pop("ano_exercicio", None)
        processo = self.model(**kwargs)
        processo.iniciar_fluxo(usuario, estado=estado)
        if any(value not in (None, "") for value in (numero_nota_empenho, data_empenho, ano_exercicio)):
            processo.registrar_documento_orcamentario(
                numero_nota_empenho=numero_nota_empenho,
                data_empenho=data_empenho,
                ano_exercicio=ano_exercicio,
            )
        return processo



class Processo(ObjetoComWorkflow):
    """Entidade principal do ciclo orçamentário e financeiro do pagamento.

    O ciclo de vida é o workflow ``processo_pagamento``: ``estado`` guarda o código do estado e só
    muda por ``transicionar`` (ou ``iniciar_fluxo`` na criação).
    """
    WORKFLOW = "processo_pagamento"

    extraorcamentario = models.BooleanField(
        "Extraorçamentário",
        default=False,
        help_text="Marque se este processo não utiliza dotação orçamentária (ex: cauções).",
    )
    credor = models.ForeignKey("cadastros.Credor", on_delete=models.PROTECT, blank=False, null=False)
    valor_bruto = models.DecimalField(max_digits=12, decimal_places=2, default=0.00, validators=[MinValueValidator(0)])
    valor_liquido = models.DecimalField(max_digits=12, decimal_places=2, default=0.00, validators=[MinValueValidator(0)])
    n_pagamento_siscac = models.CharField(max_length=50, blank=True, null=True)
    data_vencimento = models.DateField(blank=True, null=True)
    data_pagamento = models.DateField(blank=True, null=True)
    forma_pagamento = models.ForeignKey("pagamentos.FormasPagamento", on_delete=models.PROTECT, blank=False, null=False)
    tipo_pagamento = models.ForeignKey("pagamentos.TiposPagamento", on_delete=models.PROTECT, blank=False, null=False)
    subtipo_pagamento = models.ForeignKey(
        "pagamentos.SubtiposPagamento",
        on_delete=models.PROTECT,
        blank=True,
        null=True,
        verbose_name="Subtipo de Pagamento",
    )
    observacao = models.CharField(max_length=200, blank=True, null=True)
    conta = models.ForeignKey(
        "cadastros.ContasBancarias",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="processos_sacados",
        verbose_name="Conta Sacada",
    )
    detalhamento = models.CharField(max_length=200, blank=True, null=True)
    tag = models.ForeignKey("pagamentos.OpcoesEtiqueta", on_delete=models.PROTECT, blank=True, null=True)
    arquivo_final = models.FileField(
        "Processo Consolidado",
        upload_to="processos_arquivados/",
        null=True,
        blank=True,
        validators=[validar_arquivo_seguro],
    )
    # Correspondência unívoca com o sistema de processos (plano de integração, seção 5.5): número legível
    # e imutável (GECAP-AAAA/NNNNNN), UUID técnico, hash do PDF consolidado registrado e manifesto
    # (SHA-256 de cada documento, na ordem).
    numero_gecap = models.CharField("Número GeCap", max_length=20, unique=True, null=True, blank=True,
                                    editable=False)
    uuid = models.UUIDField(default=uuid_lib.uuid4, unique=True, editable=False)
    arquivo_final_hash = models.CharField("SHA-256 do consolidado registrado", max_length=64, blank=True,
                                          default="")
    manifesto_documentos = models.JSONField("Manifesto dos documentos registrados", default=list, blank=True)
    em_contingencia = models.BooleanField(
        "Em Contingência",
        default=False,
        help_text="Indica que existe uma Contingência ativa para este processo. Nenhuma operação financeira pode ser realizada enquanto este flag estiver ativo.",
    )
    # Destino do pagamento autorizado pelo ordenador (services/destino_pagamento.py): gravado na
    # autorização; o lançamento é recusado se o cadastro mudar depois.
    destino_autorizado = models.JSONField("Destino autorizado", null=True, blank=True, editable=False)
    destino_autorizado_em = models.DateTimeField("Destino congelado em", null=True, blank=True, editable=False)
    reuniao_conselho = models.ForeignKey(
        "pagamentos.ReuniaoConselhoFiscal",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="processos_em_pauta",
        verbose_name="Reunião do Conselho",
    )
    history = HistoricalRecords()
    objects = GerenciadorProcesso()
    _CAMPOS_SENSIVEIS_POS_PAGAMENTO = {
        "credor_id",
        "valor_bruto",
        "valor_liquido",
        "data_vencimento",
        "data_pagamento",
        "forma_pagamento_id",
        "tipo_pagamento_id",
        "subtipo_pagamento_id",
        "observacao",
        "detalhamento",
        "conta_id",
        "tag_id",
        "n_pagamento_siscac",
        "destino_autorizado",
        "destino_autorizado_em",
    }
    _CAMPOS_LIBERADOS_SYNC_SISCAC = {"n_pagamento_siscac"}

    class Meta:
        permissions = [
            ("operador_contas_a_pagar", "Pode operar contas a pagar"),
            ("pode_visualizar_processos_pagamento", "Pode visualizar processos de pagamento"),
            ("pode_editar_processos_pagamento", "Pode editar processos de pagamento"),
            ("pode_aprovar_contingencia_supervisor", "Pode aprovar contingências na etapa de supervisão/gerência"),
            ("pode_aprovar_contingencia_ordenador", "Pode aprovar contingências na etapa do Ordenador de Despesa"),
            ("pode_aprovar_contingencia_conselho", "Pode aprovar contingências na etapa do Conselho Fiscal"),
            ("pode_revisar_contingencia_contadora", "Pode realizar a revisão contábil final de contingências"),
            ("pode_atestar_liquidacao", "Pode atestar notas fiscais (Fiscal do Contrato)"),
            ("pode_autorizar_pagamento", "Pode autorizar pagamentos (Ordenador)"),
            ("pode_contabilizar", "Pode registrar a contabilização (Contador)"),
            ("pode_auditar_conselho", "Pode aprovar no Conselho Fiscal"),
            ("pode_presidir_conselho", "Pode cadastrar membros, montar e distribuir a pauta e concluir reuniões do Conselho Fiscal"),
            ("pode_arquivar", "Pode realizar o arquivamento definitivo de processos"),
        ]

    def __str__(self):
        """Retorna representação resumida do processo com número de empenho."""
        return f"Processo {self.n_nota_empenho or 'S/N'}"

    def _set_pending_documento_orcamentario_field(self, field_name, value):
        """Armazena campo do documento orçamentário pendente para persistência pós-save."""
        pending = getattr(self, "_pending_documento_orcamentario", {})
        pending[field_name] = value
        self._pending_documento_orcamentario = pending

    def _persist_pending_documento_orcamentario(self):
        """Persiste campos pendentes do documento orçamentário após o save do processo."""
        pending = getattr(self, "_pending_documento_orcamentario", None)
        if not pending or not self.pk:
            return

        atual = self.documentos_orcamentarios.order_by("-data_empenho", "-id").first()

        numero_nota_empenho = pending.get(
            "numero_nota_empenho",
            atual.numero_nota_empenho if atual else None,
        )
        data_empenho = pending.get("data_empenho", atual.data_empenho if atual else None)
        ano_exercicio = pending.get("ano_exercicio", atual.ano_exercicio if atual else None)

        if data_empenho and not ano_exercicio:
            ano_exercicio = data_empenho.year

        if any(value not in (None, "") for value in (numero_nota_empenho, data_empenho, ano_exercicio)):
            if not atual or not getattr(atual, "arquivo", None) or not getattr(atual, "tipo", None):
                raise ValidationError(
                    "DocumentoOrcamentario exige arquivo e tipo obrigatórios. "
                    "Cadastre o documento orçamentário completo antes de atualizar metadados de empenho."
                )

            from apps.pagamentos.domain_models.documentos import DocumentoOrcamentario

            DocumentoOrcamentario.objects.create(
                processo=self,
                arquivo=atual.arquivo,
                tipo=atual.tipo,
                numero_nota_empenho=numero_nota_empenho,
                data_empenho=data_empenho,
                ano_exercicio=ano_exercicio,
            )

        self._pending_documento_orcamentario = {}

    @property
    def documento_orcamentario_principal(self):
        """Retorna o documento orçamentário mais recente vinculado ao processo."""
        return self.documentos_orcamentarios.order_by("-data_empenho", "-id").first()

    @property
    def n_nota_empenho(self):
        """Número da nota de empenho do documento orçamentário principal."""
        doc = self.documento_orcamentario_principal
        return doc.numero_nota_empenho if doc else None

    @n_nota_empenho.setter
    def n_nota_empenho(self, value):
        """Armazena o número de empenho como campo pendente para persistência."""
        self._set_pending_documento_orcamentario_field("numero_nota_empenho", value)

    @property
    def data_empenho(self):
        """Data de empenho do documento orçamentário principal."""
        doc = self.documento_orcamentario_principal
        return doc.data_empenho if doc else None

    @data_empenho.setter
    def data_empenho(self, value):
        """Armazena a data de empenho como campo pendente para persistência."""
        self._set_pending_documento_orcamentario_field("data_empenho", value)

    @property
    def ano_exercicio(self):
        """Ano de exercício do documento orçamentário principal."""
        doc = self.documento_orcamentario_principal
        return doc.ano_exercicio if doc else None

    @ano_exercicio.setter
    def ano_exercicio(self, value):
        """Armazena o ano de exercício como campo pendente para persistência."""
        self._set_pending_documento_orcamentario_field("ano_exercicio", value)

    def registrar_documento_orcamentario(self, numero_nota_empenho=None, data_empenho=None, ano_exercicio=None):
        """Registra um novo documento orçamentário mantendo histórico de versões."""
        from apps.pagamentos.domain_models.documentos import DocumentoOrcamentario

        if isinstance(data_empenho, str):
            data_empenho = datetime.strptime(data_empenho, "%Y-%m-%d").date()  # noqa: DTZ007 — data sem horário, fuso irrelevante

        if data_empenho and not ano_exercicio:
            ano_exercicio = data_empenho.year

        if not any(value not in (None, "") for value in (numero_nota_empenho, data_empenho, ano_exercicio)):
            return None

        atual = self.documento_orcamentario_principal
        if not atual or not getattr(atual, "arquivo", None) or not getattr(atual, "tipo", None):
            raise ValidationError(
                "DocumentoOrcamentario exige arquivo e tipo obrigatórios. "
                "Cadastre o documento orçamentário completo antes de registrar metadados de empenho."
            )

        return DocumentoOrcamentario.objects.create(
            processo=self,
            arquivo=atual.arquivo,
            tipo=atual.tipo,
            numero_nota_empenho=numero_nota_empenho,
            data_empenho=data_empenho,
            ano_exercicio=ano_exercicio,
        )

    def save(self, *args, **kwargs):
        """Aplica regras de selo de domínio e persiste documentos orçamentários pendentes."""
        self._enforce_domain_seal(update_fields=kwargs.get("update_fields"))
        self._exigir_numero_gecap_imutavel()
        novo = self.pk is None
        super().save(*args, **kwargs)
        if novo and not self.numero_gecap:
            self.numero_gecap = f"GECAP-{timezone.localdate().year}/{self.pk:06d}"
            type(self).objects.filter(pk=self.pk).update(numero_gecap=self.numero_gecap)
        self._persist_pending_documento_orcamentario()

    def _exigir_numero_gecap_imutavel(self):
        if not self.pk:
            return
        atual = type(self).objects.filter(pk=self.pk).values_list("numero_gecap", flat=True).first()
        if atual and self.numero_gecap != atual:
            raise ValidationError({"numero_gecap": "O número GeCap é imutável."})

    def _enforce_domain_seal(self, update_fields=None):
        """Bloqueia mutação direta de campos sensíveis após pagamento.

        A regra impede bypass por payload direto em scripts/API quando o processo
        já está em estágios pós-pagamento, exceto em fluxos autorizados
        (contingência explícita via `_bypass_domain_seal` ou processo em contingência).
        """
        if not self.pk:
            return

        if getattr(self, "_bypass_domain_seal", False):
            return

        if self.em_contingencia:
            return

        from apps.pagamentos.fluxo import esta_selado

        if not esta_selado(self):
            return

        original = type(self).objects.get(pk=self.pk)
        campos_sensiveis = self._CAMPOS_SENSIVEIS_POS_PAGAMENTO

        if update_fields is not None:
            campos_avaliados = set(update_fields) & campos_sensiveis
        else:
            campos_avaliados = campos_sensiveis

        alterados = [
            campo for campo in campos_avaliados if getattr(self, campo) != getattr(original, campo)
        ]

        # O número de pagamento SISCAC é reconciliado por rotina de sincronização
        # e pode ser ajustado mesmo em estágios pós-pagamento.
        if alterados and set(alterados).issubset(self._CAMPOS_LIBERADOS_SYNC_SISCAC):
            return

        if alterados:
            raise ValidationError(
                {
                    "estado": (
                        "Mutação direta bloqueada: alterações de dados financeiros/cadastrais "
                        "em estágios pós-pagamento devem ocorrer via contingência aprovada."
                    )
                }
            )

    def clean(self):
        """Valida integridade dos dados do processo antes de salvar."""
        errors = {}

        if self.valor_liquido and self.valor_bruto and self.valor_liquido > self.valor_bruto:
            errors["valor_liquido"] = "Valor líquido não pode ser maior que o valor bruto."

        if self.data_pagamento and self.data_vencimento and self.data_vencimento < self.data_pagamento:
            errors["data_vencimento"] = "Data de vencimento não pode ser anterior à data de pagamento."

        if not self.credor_id:
            errors["credor"] = "Credor é obrigatório."

        if not self.forma_pagamento_id:
            errors["forma_pagamento"] = "Forma de pagamento é obrigatória."

        if not self.tipo_pagamento_id:
            errors["tipo_pagamento"] = "Tipo de pagamento é obrigatório."
        elif self.subtipo_pagamento_id and self.subtipo_pagamento.tipo_pagamento_id != self.tipo_pagamento_id:
            errors["subtipo_pagamento"] = "O subtipo não pertence ao tipo de pagamento escolhido."

        # O estado é definido pelo motor (iniciar_fluxo) na criação; persistido sem estado é erro.
        if self.pk and not self.estado:
            errors["estado"] = "Estado é obrigatório."

        if errors:
            raise ValidationError(errors)

    @property
    def valor_efetivo(self):
        """Retorna valor líquido descontado das devoluções registradas."""
        total_devolvido = self.devolucoes.aggregate(total=Sum("valor_devolvido"))["total"] or 0
        return self.valor_liquido - total_devolvido

    # ------------------------------------------------------------------ workflow
    @property
    def rotulo_estado(self) -> str:
        """Rótulo do estado na definição do workflow (o que a tela mostra)."""
        try:
            return self.estado_def.rotulo
        except (ValidationError, LookupError):
            return self.estado or ""

    @property
    def bloqueio(self) -> str:
        """Bloqueio de edição do estado atual: ``nenhum``, ``formulario``, ``somente_documentos`` ou ``total``."""
        try:
            return self.estado_def.bloqueio
        except (ValidationError, LookupError):
            return "nenhum"

    def iniciar_fluxo(self, usuario=None, *, estado=None):
        """Salva o processo novo no estado inicial (ou num estado de entrada) e registra o início."""
        from commons.workflow.api import get_workflow

        return get_workflow(self).iniciar(self, usuario, estado=estado)

    def transicionar(self, transicao, usuario, *, justificativa="", dados=None):
        """Executa a transição pelo motor (papel, origem, guardas, efeitos e trilha)."""
        from commons.workflow.api import get_workflow

        return get_workflow(self).executar(self, transicao, usuario, justificativa=justificativa, dados=dados)

    def converter_para_extraorcamentario(self, usuario, confirmar=False):
        """Reclassifica o processo a empenhar como extraorçamentário (vai direto ao pagamento)."""
        from apps.pagamentos.fluxo import acao_disponivel

        if confirmar and acao_disponivel(self, "converter_extraorcamentario"):
            self.extraorcamentario = True
            self.transicionar("converter_extraorcamentario", usuario)


# ==============================================================================
# FILE LIFECYCLE SIGNALS – arquivo final consolidado do processo
# ==============================================================================

@receiver(post_delete, sender=Processo)
def auto_delete_file_on_delete_processo(sender, instance, **kwargs):
    """Remove arquivo consolidado final ao excluir processo."""
    _delete_file(instance.arquivo_final)


@receiver(pre_save, sender=Processo)
def cleanup_old_file_on_save_processo(sender, instance, **kwargs):
    """Apaga arquivo consolidado antigo ao substituir o arquivo final do processo."""
    if not instance.pk:
        return
    try:
        old = sender.objects.get(pk=instance.pk)
    except sender.DoesNotExist:
        return
    if old.arquivo_final and old.arquivo_final.name and old.arquivo_final.name != instance.arquivo_final.name:
        _delete_file(old.arquivo_final)
