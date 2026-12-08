"""Modelos de verbas indenizatórias e seus documentos comprobatórios.

Este módulo define modelos para controle de diárias, reembolsos, jetons, auxílios e documentos comprobatórios de verbas indenizatórias.
"""

from decimal import ROUND_HALF_UP, Decimal
from urllib.parse import urlencode

from django.contrib.auth.models import User
from django.contrib.contenttypes.fields import GenericRelation
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models.signals import post_delete, pre_save
from django.dispatch import receiver
from django.utils import timezone
from simple_history.models import HistoricalRecords

from apps.verbas_indenizatorias.constants import EstadoVerba
from apps.verbas_indenizatorias.validators import (
    validar_vinculo_inicial_em_processo_selado as _validar_vinculo_inicial_em_processo_selado,
)
from commons.shared.models import DocumentoBase
from commons.shared.processo_guards import is_processo_selado as _is_processo_selado
from commons.shared.storage_utils import _delete_file
from commons.workflow.models import ObjetoComWorkflow, WorkflowQuerySet


def _expandir_update_fields(update_fields, campos_sensiveis):
    """Normaliza update_fields incluindo attnames de FKs (campo → campo_id)."""
    if update_fields is None:
        return campos_sensiveis
    expandido = set(update_fields)
    for campo in list(expandido):
        attname = f"{campo}_id"
        if attname in campos_sensiveis:
            expandido.add(attname)
    return expandido & campos_sensiveis


class SealedMutationQuerySet(WorkflowQuerySet):
    """Bloqueia mutações em massa que contornam save/clean do domínio."""

    def update(self, **kwargs):
        """Bloqueia update() em massa para proteger invariantes do domínio."""
        raise DjangoValidationError(
            "Mutações em massa via update() são proibidas neste domínio. "
            "Use métodos de entidade/serviço com validações de negócio."
        )

    def bulk_update(self, objs, fields, batch_size=None):
        """Bloqueia bulk_update() em massa para proteger invariantes do domínio."""
        raise DjangoValidationError(
            "Mutações em massa via bulk_update() são proibidas neste domínio. "
            "Use métodos de entidade/serviço com validações de negócio."
        )

    def bulk_create(self, objs, batch_size=None, ignore_conflicts=False, update_conflicts=False, update_fields=None, unique_fields=None):
        """Bloqueia bulk_create() em massa para proteger invariantes do domínio."""
        raise DjangoValidationError(
            "Inserções em massa via bulk_create() são proibidas neste domínio. "
            "Use criação canônica por entidade para garantir invariantes."
        )


class VerbaComWorkflow(ObjetoComWorkflow):
    """Base das verbas indenizatórias: ciclo de vida no workflow ``verba_indenizatoria``.

    ``estado`` (código do estado) só muda por ``transicionar``. Verba nova salva sem estado nasce
    em ``rascunho``; outro estado de entrada (``solicitada``, ``aprovada``) vem de
    ``iniciar_fluxo(usuario, estado=...)``.
    """

    WORKFLOW = "verba_indenizatoria"
    INICIAR_AO_CRIAR = True

    class Meta:
        abstract = True


class MeiosDeTransporte(models.Model):
    """Tabela de meios de transporte utilizados em diárias."""

    meio_de_transporte = models.CharField(max_length=100, unique=True)
    is_active = models.BooleanField(default=True)
    gera_reembolso_combustivel = models.BooleanField(
        "Veículo próprio (gera reembolso de combustível)",
        default=False,
        help_text="Diárias com este meio de transporte dão direito a reembolso de combustível.",
    )

    def __str__(self):
        """Retorna o nome do meio de transporte."""
        return f"{self.meio_de_transporte}"


class TiposDeVerbasIndenizatorias(models.Model):
    """Tipos de verba indenizatória suportados pelo sistema."""

    tipo_de_verba_indenizatoria = models.CharField(max_length=100, unique=True)

    is_active = models.BooleanField(default=True)

    def __str__(self):
        """Retorna o nome do tipo de verba indenizatória."""
        return f"{self.tipo_de_verba_indenizatoria}"

    class Meta:
        permissions = [
            ("pode_visualizar_verbas", "Pode visualizar verbas indenizatórias"),
            ("pode_gerenciar_jetons", "Pode gerenciar jetons"),
            ("pode_agrupar_verbas", "Pode agrupar verbas indenizatórias"),
            ("pode_gerenciar_processos_verbas", "Pode gerenciar processos de verbas"),
            ("pode_gerenciar_auxilios", "Pode gerenciar auxílios"),
            ("pode_gerenciar_reembolsos", "Pode gerenciar reembolsos"),
            ("pode_autorizar_diarias", "Pode autorizar diárias"),
            ("pode_importar_diarias", "Pode importar diárias"),
            ("pode_sincronizar_diarias_siscac", "Pode sincronizar/importar diárias via SISCAC"),
            ("pode_criar_diarias", "Pode criar diárias"),
            ("pode_gerenciar_diarias", "Pode gerenciar diárias"),
            ("operar_prestacao_contas", "Pode operar prestação de contas em nome de terceiros"),
            ("visualizar_prestacao_contas", "Pode visualizar prestações de contas"),
            ("analisar_prestacao_contas", "Pode analisar e revisar prestações de contas"),
        ]


class Tabela_Valores_Unitarios_Verbas_Indenizatorias(models.Model):
    """Tabela de valores unitários por tipo de verba e cargo/função."""

    tipo = models.ForeignKey('TiposDeVerbasIndenizatorias', on_delete=models.PROTECT, blank=True, null=True)
    cargo_funcao = models.ForeignKey('cadastros.CargosFuncoes', on_delete=models.PROTECT, blank=True, null=True)
    valor_unitario = models.DecimalField(null=True, blank=True, max_digits=12, decimal_places=2)

    def __str__(self):
        """Retorna descrição amigável da linha da tabela de valores unitários."""
        tipo = self.tipo.tipo_de_verba_indenizatoria if self.tipo_id else "Sem tipo"
        cargo = self.cargo_funcao.cargo_funcao if self.cargo_funcao_id else "Sem cargo/função"
        return f"{tipo} - {cargo}: R$ {self.valor_unitario}"

    @classmethod
    def get_valor_para_cargo_diaria(cls, cargo_funcao):
        """Obtém o valor unitário de diária para o cargo/função informado."""
        tabela = cls.objects.filter(
            cargo_funcao=cargo_funcao,
            tipo__tipo_de_verba_indenizatoria__icontains='diária'
        ).first()
        if not tabela:
            tabela = cls.objects.filter(cargo_funcao=cargo_funcao).first()
        if tabela and tabela.valor_unitario is not None:
            return tabela.valor_unitario
        return None

    class Meta:
        permissions = [
            (
                "pode_visualizar_tabela_valores_unitarios",
                "Pode visualizar tabela de valores unitários de verbas",
            ),
            (
                "pode_gerenciar_tabela_valores_unitarios",
                "Pode gerenciar tabela de valores unitários de verbas",
            ),
        ]


class Diaria(VerbaComWorkflow):
    """Solicitação/execução de diária com cálculo automático de valor."""

    TIPO_SOLICITACAO = [
        ('INICIAL', 'Concessão Inicial'),
        ('COMPLEMENTACAO', 'Complementação')
    ]

    processo = models.ForeignKey('pagamentos.Processo', on_delete=models.CASCADE, related_name='diarias', null=True, blank=True)
    beneficiario = models.ForeignKey('cadastros.Credor', on_delete=models.PROTECT, limit_choices_to={'tipo': 'PF'},
                                     verbose_name="Beneficiário", related_name='diarias_como_beneficiario')
    proponente = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name='diarias_propostas', verbose_name="Proponente")
    criado_por = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name='diarias_criadas', verbose_name="Criado por")

    tipo_solicitacao = models.CharField(max_length=20, choices=TIPO_SOLICITACAO, default='INICIAL')
    diaria_inicial = models.ForeignKey(
        'self',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='complementacoes',
        verbose_name='Diária Inicial Relacionada',
    )
    data_solicitacao = models.DateField("Data da Solicitação", default=timezone.now)
    data_saida = models.DateField("Data de Saída")
    data_retorno = models.DateField("Data de Retorno")
    cidade_origem = models.CharField("Cidade de Origem", max_length=50)
    cidade_destino = models.CharField("Cidade(s) de Destino", max_length=100)
    objetivo = models.TextField("Objetivo da Viagem")

    quantidade_diarias = models.DecimalField("Quantidade de Diárias", max_digits=4, decimal_places=1, validators=[MinValueValidator(0)])
    valor_total = models.DecimalField("Valor Total (R$)", max_digits=12, decimal_places=2, blank=True, null=True)
    meio_de_transporte = models.ForeignKey('MeiosDeTransporte', on_delete=models.PROTECT, blank=True, null=True,
                                           verbose_name="Meio de Transporte")
    autorizada = models.BooleanField("Autorizada", default=False)
    numero_siscac = models.CharField("Nº SISCAC", max_length=20, unique=True, null=True, blank=True)
    fora_da_jurisdicao = models.BooleanField(
        "Destino fora da jurisdição do órgão",
        default=False,
        help_text="Viagem para outro estado ou região. A instalação pode exigir um documento de autorização "
                  "(setting VERBAS_DOCUMENTO_EXIGIDO_FORA_JURISDICAO).",
    )

    assinaturas_autentique = GenericRelation('pagamentos.AssinaturaEletronica')

    history = HistoricalRecords()
    _CAMPOS_SENSIVEIS_POS_PAGAMENTO = {
        "beneficiario_id",
        "proponente_id",
        "tipo_solicitacao",
        "diaria_inicial_id",
        "data_saida",
        "data_retorno",
        "cidade_origem",
        "cidade_destino",
        "objetivo",
        "quantidade_diarias",
        "valor_total",
        "meio_de_transporte_id",
        "autorizada",
        "numero_siscac",
        "processo_id",
    }
    _CAMPOS_LIBERADOS_SYNC_SISCAC = {"numero_siscac"}
    objects = SealedMutationQuerySet.as_manager()

    def clean(self):
        """Valida que data_retorno é posterior ou igual a data_saida."""
        errors = {}

        if not self.pk:
            try:
                _validar_vinculo_inicial_em_processo_selado(self.processo, "diária")
            except DjangoValidationError as exc:
                if hasattr(exc, "message_dict"):
                    errors.update(exc.message_dict)
                else:
                    errors["processo"] = exc.messages[0]

        if self.data_retorno and self.data_saida:
            if self.data_retorno < self.data_saida:
                errors['data_retorno'] = 'Data de retorno não pode ser anterior à data de saída.'
            elif self.beneficiario_id:
                # Diárias canceladas/anuladas ou rejeitadas não ocupam mais o período.
                qs = Diaria.objects.filter(
                    beneficiario_id=self.beneficiario_id,
                    data_saida__lte=self.data_retorno,
                    data_retorno__gte=self.data_saida,
                ).exclude(estado__in=(EstadoVerba.CANCELADO, EstadoVerba.REJEITADA))
                if self.pk:
                    qs = qs.exclude(pk=self.pk)
                if qs.exists():
                    conflito = qs.first()
                    errors['data_saida'] = (
                        f'Conflito de datas: o beneficiário já possui a diária #{conflito.pk} '
                        f'no período {conflito.data_saida.strftime("%d/%m/%Y")} – '
                        f'{conflito.data_retorno.strftime("%d/%m/%Y")}.'
                    )

        if self.tipo_solicitacao == 'COMPLEMENTACAO':
            if not self.diaria_inicial_id:
                errors['diaria_inicial'] = 'Selecione a diária inicial para complementação.'
            else:
                if self.diaria_inicial.tipo_solicitacao != 'INICIAL':
                    errors['diaria_inicial'] = 'A diária relacionada deve ser do tipo inicial.'
                if self.beneficiario_id and self.diaria_inicial.beneficiario_id != self.beneficiario_id:
                    errors['diaria_inicial'] = 'A diária inicial deve pertencer ao mesmo beneficiário.'
                if self.pk and self.diaria_inicial_id == self.pk:
                    errors['diaria_inicial'] = 'A diária inicial não pode ser a própria diária de complementação.'

        if self.tipo_solicitacao == 'INICIAL' and self.diaria_inicial_id and self.pk and self.diaria_inicial_id != self.pk:
            errors['diaria_inicial'] = 'Diárias iniciais não podem apontar para outra diária.'

        # Regra: datas só podem ser alteradas se preservarem a quantidade de diárias original.
        if self.pk and not getattr(self, '_bypass_domain_seal', False) and 'data_saida' not in errors:
            original = (
                type(self).objects
                .filter(pk=self.pk)
                .values('data_saida', 'data_retorno', 'quantidade_diarias')
                .first()
            )
            if original:
                datas_alteradas = (
                    self.data_saida != original['data_saida']
                    or self.data_retorno != original['data_retorno']
                )
                if datas_alteradas and self.data_saida and self.data_retorno:
                    nova_qtd = self.calcular_quantidade_diarias()
                    if nova_qtd is None:
                        nova_qtd = self.quantidade_diarias
                    if nova_qtd != original['quantidade_diarias']:
                        errors['data_saida'] = (
                            f'As novas datas resultariam em {nova_qtd} diária(s), mas a quantidade '
                            f'original é {original["quantidade_diarias"]}. '
                            'A quantidade de diárias não pode ser alterada.'
                        )

        if errors:
            raise DjangoValidationError(errors)

    def calcular_valor_total(self):
        """Calcula o valor total da diária conforme cargo/função do beneficiário."""
        if not self.beneficiario_id or not self.quantidade_diarias:
            return None
        credor = self.beneficiario
        if not credor.cargo_funcao_id:
            return None
        valor_unitario = Tabela_Valores_Unitarios_Verbas_Indenizatorias.get_valor_para_cargo_diaria(credor.cargo_funcao)
        if valor_unitario is not None:
            # Quantidade tem 1 casa (ex.: 2,5) e o valor unitário 2: o produto teria 3 casas e
            # reprovaria no full_clean() de save() (valor_total aceita 2).
            return (valor_unitario * Decimal(self.quantidade_diarias)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        return None

    def calcular_quantidade_diarias(self):
        """Calcula quantidade de diárias conforme tipo e intervalo de datas."""
        if not self.data_saida or not self.data_retorno:
            return self.quantidade_diarias

        diferenca_dias = (self.data_retorno - self.data_saida).days
        if diferenca_dias < 0:
            return self.quantidade_diarias

        if self.tipo_solicitacao == 'INICIAL':
            return Decimal(diferenca_dias) + Decimal('0.5')
        return Decimal(diferenca_dias)

    def save(self, *args, **kwargs):
        """Atualiza valor total calculado antes da persistência."""
        self._enforce_domain_seal(update_fields=kwargs.get("update_fields"))

        calculada = self.calcular_quantidade_diarias()
        if calculada is not None:
            self.quantidade_diarias = calculada

        calculado = self.calcular_valor_total()
        if calculado is not None:
            self.valor_total = calculado

        self.full_clean()
        super().save(*args, **kwargs)

        # Modo canônico: diária inicial referencia a si mesma para rastreabilidade de cadeia.
        if self.tipo_solicitacao == 'INICIAL' and self.diaria_inicial_id != self.pk:
            self.diaria_inicial = self
            super().save(update_fields=['diaria_inicial'])

    @property
    def descricao_meios_transporte(self):
        """Meio de transporte da solicitação (a SCD tem um só)."""
        return str(self.meio_de_transporte) if self.meio_de_transporte_id else ""

    @property
    def usa_veiculo_proprio(self):
        """Meio de transporte que dá direito a pedir reembolso de combustível (veículo próprio).

        A diária segue a SCD: origem, destino(s) e um meio de transporte. Os trechos feitos em veículo
        próprio ficam no reembolso, que é uma solicitação à parte (opcional).
        """
        return bool(self.meio_de_transporte_id and self.meio_de_transporte.gera_reembolso_combustivel)

    def _enforce_domain_seal(self, update_fields=None):
        """Bloqueia alterações em campos sensíveis quando o processo está pós-pagamento."""
        if getattr(self, '_bypass_domain_seal', False):
            return

        if not self.pk:
            _validar_vinculo_inicial_em_processo_selado(self.processo, "diária")
            return

        original = type(self).objects.get(pk=self.pk)
        processo_original = original.processo
        processo_atual = self.processo
        if not (_is_processo_selado(processo_atual) or _is_processo_selado(processo_original)):
            return

        campos_sensiveis = self._CAMPOS_SENSIVEIS_POS_PAGAMENTO
        campos_avaliados = _expandir_update_fields(update_fields, campos_sensiveis)
        alterados = [campo for campo in campos_avaliados if getattr(self, campo) != getattr(original, campo)]

        # O número SISCAC da diária pode ser reconciliado pela rotina de sync
        # sem exigir contingência, inclusive em estágios pós-pagamento.
        if alterados and set(alterados).issubset(self._CAMPOS_LIBERADOS_SYNC_SISCAC):
            return

        if alterados:
            raise DjangoValidationError(
                {
                    "status": (
                        "Mutação direta bloqueada: diária vinculada a processo em estágio pós-pagamento. "
                        "Use fluxo de contingência aprovado para ajustes."
                    )
                }
            )

    def delete(self, *args, **kwargs):
        """Bloqueia exclusão de diária vinculada a processo pós-pagamento."""
        if _is_processo_selado(self.processo):
            raise DjangoValidationError(
                {
                    "status": (
                        "Exclusão bloqueada: diária vinculada a processo em estágio pós-pagamento. "
                        "Use fluxo de contingência aprovado para ajustes."
                    )
                }
            )
        self._enforce_domain_seal()
        return super().delete(*args, **kwargs)

    def __str__(self):
        """Retorna identificação textual da diária."""
        return f"Diária {self.numero_siscac} - {self.beneficiario}"

    @property
    def comprovantes(self):
        """Retorna documentos de comprovação da prestação de contas da diária."""
        prestacao = getattr(self, "prestacao_contas", None)
        if prestacao:
            return prestacao.documentos.all()
        return DocumentoComprovacao.objects.none()

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(data_retorno__gte=models.F("data_saida")),
                name="diaria_data_retorno_gte_saida_chk",
            ),
            models.CheckConstraint(
                condition=models.Q(quantidade_diarias__gte=0),
                name="diaria_qtd_nao_negativa_chk",
            ),
            models.CheckConstraint(
                condition=models.Q(valor_total__isnull=True) | models.Q(valor_total__gte=0),
                name="diaria_valor_total_nao_negativo_chk",
            ),
        ]


class DocumentoDiaria(DocumentoBase):
    """Documento comprobatório associado a diária."""

    diaria = models.ForeignKey('Diaria', on_delete=models.CASCADE, related_name='documentos')
    history = HistoricalRecords()


class PrestacaoContasDiaria(ObjetoComWorkflow):
    """Prestação de contas da diária: workflow ``prestacao_contas`` (aberta → encerrada → aceita)."""

    WORKFLOW = "prestacao_contas"
    INICIAR_AO_CRIAR = True

    ESTADO_ABERTA = "aberta"
    ESTADO_ENCERRADA = "encerrada"
    ESTADO_ACEITA = "aceita"

    diaria = models.OneToOneField('Diaria', on_delete=models.PROTECT, related_name='prestacao_contas')
    criado_em = models.DateTimeField(auto_now_add=True)
    encerrado_em = models.DateTimeField(null=True, blank=True)
    encerrado_por = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='prestacoes_diaria_encerradas')
    history = HistoricalRecords()

    @property
    def aberta(self) -> bool:
        """Ainda recebe comprovantes."""
        return self.estado == self.ESTADO_ABERTA


class DocumentoComprovacao(DocumentoBase):
    """Comprovante anexado pelo usuário na prestação de contas da diária."""

    prestacao = models.ForeignKey('PrestacaoContasDiaria', on_delete=models.CASCADE, related_name='documentos')
    history = HistoricalRecords()


class DevolucaoDiaria(models.Model):
    """Devolução parcial registrada para ajuste de diária sem edição direta do título pago."""

    diaria = models.ForeignKey('Diaria', on_delete=models.PROTECT, related_name='devolucoes')
    valor_devolvido = models.DecimalField(max_digits=12, decimal_places=2, validators=[MinValueValidator(Decimal('0.01'))])
    data_devolucao = models.DateField()
    motivo = models.TextField()
    registrado_por = models.ForeignKey(User, on_delete=models.PROTECT)
    criado_em = models.DateTimeField(auto_now_add=True)
    history = HistoricalRecords()

    def clean(self):
        """Valida que a soma das devoluções da diária não excede o seu valor total."""
        if not (self.diaria_id and self.valor_devolvido):
            return

        valor_total = self.diaria.valor_total
        if valor_total is None:
            raise DjangoValidationError(
                {'valor_devolvido': 'A diária não possui valor total calculado; não é possível registrar devolução.'}
            )

        ja_devolvido = (
            DevolucaoDiaria.objects.filter(diaria_id=self.diaria_id)
            .exclude(pk=self.pk)
            .aggregate(total=models.Sum('valor_devolvido'))['total']
        ) or Decimal(0)

        if self.valor_devolvido > valor_total:
            raise DjangoValidationError(
                {'valor_devolvido': 'Valor devolvido não pode exceder o valor total da diária.'}
            )
        if ja_devolvido + self.valor_devolvido > valor_total:
            saldo = valor_total - ja_devolvido
            raise DjangoValidationError(
                {
                    'valor_devolvido': (
                        f'A soma das devoluções excederia o valor total da diária. '
                        f'Já devolvido: R$ {ja_devolvido:.2f}; saldo disponível: R$ {max(saldo, Decimal(0)):.2f}.'
                    )
                }
            )


STATUS_CONTINGENCIA_DIARIA = [
    ("PENDENTE_SUPERVISOR", "Pendente Supervisor"),
    ("APROVADA", "Aprovada"),
    ("REJEITADA", "Rejeitada"),
]

_CAMPOS_PERMITIDOS_CONTINGENCIA_DIARIA = {
    "numero_siscac",
    "cidade_origem",
    "cidade_destino",
    "objetivo",
    "proponente_id",
    "meio_de_transporte_id",
}


class ContingenciaDiaria(models.Model):
    """Solicitação formal de retificação de diária com aprovação hierárquica."""

    diaria = models.ForeignKey('Diaria', on_delete=models.PROTECT, related_name='contingencias')
    solicitante = models.ForeignKey(
        User, on_delete=models.PROTECT, related_name='contingencias_diaria_solicitadas'
    )
    justificativa = models.TextField("Justificativa")
    campo_corrigido = models.CharField("Campo Corrigido", max_length=100)
    valor_anterior = models.TextField("Valor Anterior", blank=True)
    valor_proposto = models.TextField("Valor Proposto")
    status = models.CharField(
        max_length=25, choices=STATUS_CONTINGENCIA_DIARIA, default="PENDENTE_SUPERVISOR"
    )
    aprovado_por = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='contingencias_diaria_aprovadas',
    )
    data_aprovacao = models.DateTimeField(null=True, blank=True)
    parecer = models.TextField("Parecer", null=True, blank=True)
    criado_em = models.DateTimeField(auto_now_add=True)
    history = HistoricalRecords()

    class Meta:
        verbose_name = "Contingência de Diária"
        verbose_name_plural = "Contingências de Diárias"
        ordering = ["-criado_em"]

    def __str__(self):
        return f"Contingência #{self.pk} – Diária #{self.diaria_id} [{self.get_status_display()}]"


# Estados da diária que ainda admitem cadastrar reembolso de combustível para ela.
_ESTADOS_DIARIA_ACEITAM_REEMBOLSO = {
    EstadoVerba.RASCUNHO,
    EstadoVerba.SOLICITADA,
    EstadoVerba.APROVADA,
    EstadoVerba.REVISADA,
    EstadoVerba.ENVIADA_PAGAMENTO,
}
# Reembolsos que não contam mais (não ocupam a diária, não seguem o processo dela).
ESTADOS_REEMBOLSO_INATIVOS = {EstadoVerba.CANCELADO, EstadoVerba.REJEITADA}


def url_rota_google_maps(trechos):
    """URL de rota de carro no Google Maps ligando origem/destino dos trechos, na ordem."""
    pontos = []
    for trecho in trechos:
        if not pontos or pontos[-1] != trecho.origem:
            pontos.append(trecho.origem)
        pontos.append(trecho.destino)
    if len(pontos) < 2:
        return ""
    params = {"api": "1", "origin": pontos[0], "destination": pontos[-1], "travelmode": "driving"}
    if len(pontos) > 2:
        params["waypoints"] = "|".join(pontos[1:-1])
    return "https://www.google.com/maps/dir/?" + urlencode(params)


def calcular_valor_reembolso_combustivel(preco_combustivel, distancia_km, percentual):
    """Regra CRECI-SC: percentual (20%) do preço médio da gasolina × km rodados, em centavos."""
    if preco_combustivel is None or distancia_km is None or percentual is None:
        return None
    valor = Decimal(preco_combustivel) * Decimal(distancia_km) * Decimal(percentual) / Decimal(100)
    return valor.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _percentual_reembolso_padrao():
    from django.conf import settings

    return Decimal(str(getattr(settings, "VERBAS_PERCENTUAL_REEMBOLSO_COMBUSTIVEL", "20")))


class ReembolsoCombustivel(VerbaComWorkflow):
    """Reembolso de combustível de uma diária feita com veículo próprio.

    É uma solicitação à parte e opcional, enviada junto com a diária (ou lançada depois pelo contas a
    pagar). Quem solicita informa os trechos feitos em veículo próprio (``TrechoReembolso``); a diária
    guarda só origem, destino(s) e o meio de transporte, como a SCD. O contas a pagar informa depois o
    preço médio da gasolina no estado para o período e os km rodados; o sistema calcula
    ``valor_total`` = percentual × preço × km. Beneficiário, datas e cidades vêm da diária. O pagamento
    é em processo próprio, pelo agrupamento de reembolsos revisados (não no processo da diária).
    """

    processo = models.ForeignKey('pagamentos.Processo', on_delete=models.CASCADE, related_name='reembolsos_combustivel', null=True,
                                 blank=True)
    diaria = models.ForeignKey('Diaria', on_delete=models.PROTECT, related_name='reembolsos_combustivel',
                               verbose_name="Diária")
    numero_sequencial = models.CharField("Número Sequencial", max_length=50, blank=True, default="")
    beneficiario = models.ForeignKey('cadastros.Credor', on_delete=models.PROTECT, limit_choices_to={'tipo': 'PF'},
                                     verbose_name="Beneficiário")

    data_saida = models.DateField("Data de Saída")
    data_retorno = models.DateField("Data de Retorno")
    cidade_origem = models.CharField("Cidade de Origem", max_length=50)
    cidade_destino = models.CharField("Cidade(s) de Destino", max_length=100)

    distancia_km = models.DecimalField(
        "Distância Percorrida (KM)", max_digits=7, decimal_places=2, validators=[MinValueValidator(Decimal("0.1"))],
        null=True, blank=True,
        help_text="Total dos trechos do reembolso (ida e volta). Informado pelo contas a pagar.",
    )
    preco_combustivel = models.DecimalField(
        "Preço Médio da Gasolina no Estado (R$/L)", max_digits=6, decimal_places=3,
        validators=[MinValueValidator(Decimal("0.001"))], null=True, blank=True,
        help_text="Preço médio no estado para o período da viagem. Informado pelo contas a pagar.",
    )
    distancia_ida_km = models.DecimalField(
        "Distância de Ida (KM)", max_digits=7, decimal_places=2, validators=[MinValueValidator(Decimal("0.1"))],
        null=True, blank=True,
        help_text="Só a ida, da cidade de origem ao destino. Usada quando a instalação fixa distância mínima "
                  "(VERBAS_REEMBOLSO_DISTANCIA_MINIMA_KM).",
    )
    destino_nao_limitrofe = models.BooleanField(
        "Destino não é limítrofe nem da mesma região metropolitana",
        default=False,
        help_text="O destino não é município limítrofe nem da mesma região metropolitana, aglomeração urbana "
                  "ou microrregião da origem. Exigido quando a instalação liga "
                  "VERBAS_REEMBOLSO_EXIGE_DESTINO_NAO_LIMITROFE.",
    )
    percentual_reembolso = models.DecimalField(
        "Percentual sobre o Preço (%)", max_digits=5, decimal_places=2, default=_percentual_reembolso_padrao,
        validators=[MinValueValidator(Decimal("0.01"))],
    )

    valor_total = models.DecimalField("Valor do Reembolso (R$)", max_digits=12, decimal_places=2,
                                      validators=[MinValueValidator(0)], default=Decimal("0.00"))
    objetivo = models.CharField("Objetivo", max_length=200, blank=True, null=True)
    history = HistoricalRecords()
    _CAMPOS_SENSIVEIS_POS_PAGAMENTO = {
        "processo_id",
        "diaria_id",
        "beneficiario_id",
        "data_saida",
        "data_retorno",
        "cidade_origem",
        "cidade_destino",
        "distancia_km",
        "distancia_ida_km",
        "preco_combustivel",
        "destino_nao_limitrofe",
        "percentual_reembolso",
        "valor_total",
        "objetivo",
    }
    objects = SealedMutationQuerySet.as_manager()

    def _processo_referencia(self):
        """O processo do próprio reembolso (pago em processo separado do da diária)."""
        return self.processo if self.processo_id else None

    def copiar_dados_da_diaria(self):
        """Beneficiário, período, cidades e objetivo são os da diária."""
        diaria = self.diaria
        self.beneficiario_id = diaria.beneficiario_id
        self.data_saida = diaria.data_saida
        self.data_retorno = diaria.data_retorno
        self.cidade_origem = diaria.cidade_origem
        self.cidade_destino = diaria.cidade_destino
        if not self.objetivo:
            self.objetivo = (diaria.objetivo or "")[:200] or None

    @property
    def trechos_veiculo_proprio(self):
        """Trechos feitos em veículo próprio, informados na solicitação do reembolso."""
        return self.trechos.all() if self.pk else TrechoReembolso.objects.none()

    def url_rota_veiculo_proprio(self):
        """Link de consulta (Google Maps, sem chave de API) da rota dos trechos do reembolso.

        Apoio ao operador de contas a pagar, que informa os km: a quilometragem não é pedida na
        solicitação, apenas as cidades de cada trecho.
        """
        return url_rota_google_maps(self.trechos_veiculo_proprio) if self.pk else ""

    def criar_trechos_padrao(self):
        """Ida (origem → destino) na saída e volta na data de retorno, a partir da diária."""
        TrechoReembolso.objects.bulk_create([
            TrechoReembolso(reembolso=self, ordem=1, origem=self.cidade_origem, destino=self.cidade_destino,
                            data=self.data_saida),
            TrechoReembolso(reembolso=self, ordem=2, origem=self.cidade_destino, destino=self.cidade_origem,
                            data=self.data_retorno),
        ])

    @property
    def calculo_informado(self):
        return self.preco_combustivel is not None and self.distancia_km is not None

    def calcular_valor(self):
        valor = calcular_valor_reembolso_combustivel(
            self.preco_combustivel, self.distancia_km, self.percentual_reembolso
        )
        self.valor_total = valor if valor is not None else Decimal("0.00")
        return self.valor_total

    def _erros_regras_da_instalacao(self):
        """Regras ligadas por configuração da instalação (ex.: CRECI-SC); o código base não as impõe.

        Valem quando o contas a pagar informa os km do reembolso.
        """
        from django.conf import settings

        errors = {}
        if self.distancia_km is None:
            return errors
        minima = getattr(settings, "VERBAS_REEMBOLSO_DISTANCIA_MINIMA_KM", None)
        if minima not in (None, ""):
            # A distância mínima vale para a ida (origem → destino), não para o total rodado.
            if self.distancia_ida_km is None:
                errors["distancia_ida_km"] = "Informe a distância de ida (origem → destino), em km."
            elif self.distancia_ida_km <= Decimal(str(minima)):
                errors["distancia_ida_km"] = (
                    f"Reembolso de combustível só é devido para distância de ida acima de {minima} km."
                )
        if getattr(settings, "VERBAS_REEMBOLSO_EXIGE_DESTINO_NAO_LIMITROFE", False) and not self.destino_nao_limitrofe:
            errors["destino_nao_limitrofe"] = (
                "Confirme que o destino não é município limítrofe nem da mesma região metropolitana, "
                "aglomeração urbana ou microrregião da origem: nesses casos não há reembolso."
            )
        return errors

    def _validar_diaria(self):
        """Diária com veículo próprio, ainda não paga/cancelada, sem outro reembolso ativo."""
        diaria = self.diaria
        if not diaria.usa_veiculo_proprio:
            return (
                "Reembolso de combustível só cabe em diária com meio de transporte veículo próprio "
                f"(a diária #{diaria.pk} é {diaria.descricao_meios_transporte or 'sem meio de transporte'})."
            )
        if diaria.estado not in _ESTADOS_DIARIA_ACEITAM_REEMBOLSO:
            return f"A diária #{diaria.pk} está {diaria.rotulo_estado} e não aceita reembolso de combustível."
        outros = diaria.reembolsos_combustivel.exclude(estado__in=ESTADOS_REEMBOLSO_INATIVOS)
        if self.pk:
            outros = outros.exclude(pk=self.pk)
        if outros.exists():
            return f"A diária #{diaria.pk} já tem o reembolso de combustível #{outros.first().pk}."
        return None

    def clean(self):
        """Valida a diária, copia os dados da viagem e calcula o valor."""
        errors = {}
        if self.diaria_id:
            diaria_mudou = not self.pk or type(self).objects.filter(pk=self.pk).exclude(diaria_id=self.diaria_id).exists()
            if diaria_mudou:
                erro = self._validar_diaria()
                if erro:
                    errors["diaria"] = erro
            self.copiar_dados_da_diaria()
        if self.percentual_reembolso is None:
            self.percentual_reembolso = _percentual_reembolso_padrao()
        self.calcular_valor()

        processo_referencia = self._processo_referencia()
        if not self.pk:
            try:
                _validar_vinculo_inicial_em_processo_selado(processo_referencia, "reembolso")
            except DjangoValidationError as exc:
                if hasattr(exc, "message_dict"):
                    errors.update(exc.message_dict)
                else:
                    errors["processo"] = exc.messages[0]

        if self.data_saida and self.data_retorno and self.data_retorno < self.data_saida:
            errors["data_retorno"] = "Data de retorno não pode ser anterior à data de saída."
        errors.update(self._erros_regras_da_instalacao())
        if errors:
            raise DjangoValidationError(errors)

    def _enforce_domain_seal(self, update_fields=None):
        """Bloqueia alterações em campos sensíveis quando o processo está pós-pagamento."""
        processo_atual = self._processo_referencia()
        if not self.pk:
            _validar_vinculo_inicial_em_processo_selado(processo_atual, "reembolso")
            return

        original = type(self).objects.get(pk=self.pk)
        processo_original = original._processo_referencia()
        if not (_is_processo_selado(processo_atual) or _is_processo_selado(processo_original)):
            return

        campos_sensiveis = self._CAMPOS_SENSIVEIS_POS_PAGAMENTO
        campos_avaliados = _expandir_update_fields(update_fields, campos_sensiveis)
        alterados = [campo for campo in campos_avaliados if getattr(self, campo) != getattr(original, campo)]

        if alterados:
            raise DjangoValidationError(
                {
                    "status": (
                        "Mutação direta bloqueada: reembolso vinculado a processo em estágio pós-pagamento. "
                        "Use fluxo de contingência aprovado para ajustes."
                    )
                }
            )

    def save(self, *args, **kwargs):
        """Aplica domain seal, copia os dados da diária, calcula o valor, valida e persiste."""
        if self.diaria_id:
            self.copiar_dados_da_diaria()
        if self.percentual_reembolso is None:
            self.percentual_reembolso = _percentual_reembolso_padrao()
        self.calcular_valor()
        self._enforce_domain_seal(update_fields=kwargs.get("update_fields"))
        self.full_clean()
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        """Bloqueia exclusão de reembolso vinculado a processo pós-pagamento."""
        if _is_processo_selado(self._processo_referencia()):
            raise DjangoValidationError(
                {
                    "status": (
                        "Exclusão bloqueada: reembolso vinculado a processo em estágio pós-pagamento. "
                        "Use fluxo de contingência aprovado para ajustes."
                    )
                }
            )
        self._enforce_domain_seal()
        return super().delete(*args, **kwargs)

    def __str__(self):
        return f"Reembolso de Combustível: {self.numero_sequencial} - {self.beneficiario}"

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(data_retorno__gte=models.F("data_saida")),
                name="reembolso_data_retorno_gte_saida_chk",
            ),
            models.CheckConstraint(
                condition=models.Q(valor_total__gte=0),
                name="reembolso_valor_total_nao_negativo_chk",
            ),
        ]


class TrechoReembolso(models.Model):
    """Trecho feito em veículo próprio, informado na solicitação do reembolso de combustível.

    Uma viagem pode combinar meios (ex.: ida de carro próprio até a delegacia e depois veículo do
    órgão); só os trechos em veículo próprio entram aqui. A ida e a volta são criadas a partir da
    diária e podem ser ajustadas.
    """

    reembolso = models.ForeignKey('ReembolsoCombustivel', on_delete=models.CASCADE, related_name='trechos')
    ordem = models.PositiveSmallIntegerField("Ordem", default=1)
    origem = models.CharField("Origem", max_length=100)
    destino = models.CharField("Destino", max_length=100)
    data = models.DateField("Data")
    history = HistoricalRecords()

    class Meta:
        ordering = ["reembolso_id", "ordem", "id"]
        verbose_name = "Trecho do reembolso de combustível"
        verbose_name_plural = "Trechos do reembolso de combustível"

    def __str__(self):
        return f"{self.origem} → {self.destino} ({self.data:%d/%m/%Y})"


class DocumentoReembolso(DocumentoBase):
    """Documento comprobatório associado a reembolso."""

    reembolso = models.ForeignKey('ReembolsoCombustivel', on_delete=models.CASCADE, related_name='documentos')
    history = HistoricalRecords()


class Jeton(VerbaComWorkflow):
    """Pagamento de jeton para participação em reunião/sessão."""

    processo = models.ForeignKey('pagamentos.Processo', on_delete=models.CASCADE, related_name='jetons', null=True, blank=True)
    numero_sequencial = models.CharField("Número Sequencial", max_length=50)
    beneficiario = models.ForeignKey('cadastros.Credor', on_delete=models.PROTECT, limit_choices_to={'tipo': 'PF'},
                                     verbose_name="Conselheiro(a)")

    reuniao = models.CharField("Reunião/Sessão de Referência", max_length=7)
    data_evento = models.DateField("Data do Evento", blank=True, null=True)
    local_evento = models.CharField("Local do Evento", max_length=150, blank=True, null=True)

    valor_total = models.DecimalField("Valor Total (R$)", max_digits=12, decimal_places=2, validators=[MinValueValidator(0)])
    history = HistoricalRecords()
    _CAMPOS_SENSIVEIS_POS_PAGAMENTO = {
        "processo_id",
        "numero_sequencial",
        "beneficiario_id",
        "reuniao",
        "data_evento",
        "local_evento",
        "valor_total",
    }
    objects = SealedMutationQuerySet.as_manager()

    def clean(self):
        """Valida restrições de vinculação do jeton em processo."""
        if not self.pk:
            _validar_vinculo_inicial_em_processo_selado(self.processo, "jeton")

    def _enforce_domain_seal(self, update_fields=None):
        """Bloqueia alterações em campos sensíveis quando o processo está pós-pagamento."""
        if not self.pk:
            _validar_vinculo_inicial_em_processo_selado(self.processo, "jeton")
            return

        original = type(self).objects.get(pk=self.pk)
        processo_original = original.processo
        processo_atual = self.processo
        if not (_is_processo_selado(processo_atual) or _is_processo_selado(processo_original)):
            return

        campos_sensiveis = self._CAMPOS_SENSIVEIS_POS_PAGAMENTO
        campos_avaliados = _expandir_update_fields(update_fields, campos_sensiveis)
        alterados = [campo for campo in campos_avaliados if getattr(self, campo) != getattr(original, campo)]

        if alterados:
            raise DjangoValidationError(
                {
                    "status": (
                        "Mutação direta bloqueada: jeton vinculado a processo em estágio pós-pagamento. "
                        "Use fluxo de contingência aprovado para ajustes."
                    )
                }
            )

    def save(self, *args, **kwargs):
        """Aplica domain seal, valida e persiste o jeton."""
        self._enforce_domain_seal(update_fields=kwargs.get("update_fields"))
        self.full_clean()
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        """Bloqueia exclusão de jeton vinculado a processo pós-pagamento."""
        if _is_processo_selado(self.processo):
            raise DjangoValidationError(
                {
                    "status": (
                        "Exclusão bloqueada: jeton vinculado a processo em estágio pós-pagamento. "
                        "Use fluxo de contingência aprovado para ajustes."
                    )
                }
            )
        self._enforce_domain_seal()
        return super().delete(*args, **kwargs)

    def __str__(self):
        """Retorna identificação textual do jeton."""
        return f"Jeton {self.reuniao} - {self.beneficiario}"

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(valor_total__gte=0),
                name="jeton_valor_total_nao_negativo_chk",
            ),
        ]


class DocumentoJeton(DocumentoBase):
    """Documento comprobatório associado a jeton."""

    jeton = models.ForeignKey('Jeton', on_delete=models.CASCADE, related_name='documentos')
    history = HistoricalRecords()


class AuxilioRepresentacao(VerbaComWorkflow):
    """Pagamento de auxílio representação para beneficiário elegível."""

    processo = models.ForeignKey('pagamentos.Processo', on_delete=models.CASCADE, related_name='auxilios_representacao', null=True,
                                 blank=True)
    numero_sequencial = models.CharField("Número Sequencial", max_length=50)
    beneficiario = models.ForeignKey('cadastros.Credor', on_delete=models.PROTECT, limit_choices_to={'tipo': 'PF'},
                                     verbose_name="Beneficiário")

    objetivo = models.CharField("Evento/Motivo da Representação", max_length=200, blank=True, null=True,
                                            help_text="Preencha se for representação em evento específico")
    data_evento = models.DateField("Data do Evento", blank=True, null=True)
    local_evento = models.CharField("Local do Evento", max_length=150, blank=True, null=True)

    valor_total = models.DecimalField("Valor Total (R$)", max_digits=12, decimal_places=2, validators=[MinValueValidator(0)])
    history = HistoricalRecords()
    _CAMPOS_SENSIVEIS_POS_PAGAMENTO = {
        "processo_id",
        "numero_sequencial",
        "beneficiario_id",
        "objetivo",
        "data_evento",
        "local_evento",
        "valor_total",
    }
    objects = SealedMutationQuerySet.as_manager()

    def clean(self):
        """Valida restrições de vinculação do auxílio em processo."""
        if not self.pk:
            _validar_vinculo_inicial_em_processo_selado(self.processo, "auxílio")

    def _enforce_domain_seal(self, update_fields=None):
        """Bloqueia alterações em campos sensíveis quando o processo está pós-pagamento."""
        if not self.pk:
            _validar_vinculo_inicial_em_processo_selado(self.processo, "auxílio")
            return

        original = type(self).objects.get(pk=self.pk)
        processo_original = original.processo
        processo_atual = self.processo
        if not (_is_processo_selado(processo_atual) or _is_processo_selado(processo_original)):
            return

        campos_sensiveis = self._CAMPOS_SENSIVEIS_POS_PAGAMENTO
        campos_avaliados = _expandir_update_fields(update_fields, campos_sensiveis)
        alterados = [campo for campo in campos_avaliados if getattr(self, campo) != getattr(original, campo)]

        if alterados:
            raise DjangoValidationError(
                {
                    "status": (
                        "Mutação direta bloqueada: auxílio vinculado a processo em estágio pós-pagamento. "
                        "Use fluxo de contingência aprovado para ajustes."
                    )
                }
            )

    def save(self, *args, **kwargs):
        """Aplica domain seal, valida e persiste o auxílio de representação."""
        self._enforce_domain_seal(update_fields=kwargs.get("update_fields"))
        self.full_clean()
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        """Bloqueia exclusão de auxílio vinculado a processo pós-pagamento."""
        if _is_processo_selado(self.processo):
            raise DjangoValidationError(
                {
                    "status": (
                        "Exclusão bloqueada: auxílio vinculado a processo em estágio pós-pagamento. "
                        "Use fluxo de contingência aprovado para ajustes."
                    )
                }
            )
        self._enforce_domain_seal()
        return super().delete(*args, **kwargs)

    def __str__(self):
        """Retorna identificação textual do auxílio de representação."""
        return f"Aux. Representação {self.numero_sequencial} - {self.beneficiario}"

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(valor_total__gte=0),
                name="auxilio_valor_total_nao_negativo_chk",
            ),
        ]


class DocumentoAuxilio(DocumentoBase):
    """Documento comprobatório associado a auxílio de representação."""

    auxilio = models.ForeignKey('AuxilioRepresentacao', on_delete=models.CASCADE, related_name='documentos')
    history = HistoricalRecords()


def _make_verba_delete_signal(model_cls):
    """Cria e registra sinal de exclusão para remover arquivo físico do documento."""
    @receiver(post_delete, sender=model_cls, weak=False)
    def _auto_delete(sender, instance, **kwargs):
        """Remove arquivo do storage quando o registro de documento é excluído."""
        _delete_file(instance.arquivo)
    _auto_delete.__name__ = f'auto_delete_file_{model_cls.__name__.lower()}'
    _auto_delete.__qualname__ = _auto_delete.__name__
    return _auto_delete


def _make_verba_presave_signal(model_cls):
    """Cria e registra sinal pre_save para limpar arquivo antigo substituído."""
    @receiver(pre_save, sender=model_cls, weak=False)
    def _cleanup_old_file(sender, instance, **kwargs):
        """Apaga versão anterior do arquivo quando há substituição no mesmo registro."""
        if not instance.pk:
            return
        try:
            old = sender.objects.get(pk=instance.pk)
        except sender.DoesNotExist:
            return
        if old.arquivo and old.arquivo.name and old.arquivo.name != instance.arquivo.name:
            _delete_file(old.arquivo)
    _cleanup_old_file.__name__ = f'cleanup_old_file_{model_cls.__name__.lower()}'
    _cleanup_old_file.__qualname__ = _cleanup_old_file.__name__
    return _cleanup_old_file


for _doc_model in (DocumentoDiaria, DocumentoComprovacao, DocumentoReembolso, DocumentoJeton, DocumentoAuxilio):
    _make_verba_delete_signal(_doc_model)
    _make_verba_presave_signal(_doc_model)

