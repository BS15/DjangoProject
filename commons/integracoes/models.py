"""Referência externa (correspondência 1:1), fila de envios (outbox) e o estado do sistema falso.

Plano: ``docs/arquitetura/plano_integracao_sistema_processos.md``, seções 5.4, 5.5 e 8.
"""

from __future__ import annotations

import uuid

from django.conf import settings
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.db import models
from django.db.models import Q


class ReferenciaExterna(models.Model):
    """Liga um objeto do GeCap a um registro no sistema externo. O banco recusa a ambiguidade.

    * um registro externo (sistema, tipo, identificador) só se liga a **um** objeto;
    * um objeto só tem **uma** referência ativa por (sistema, tipo): um processo principal.
    Trocar uma referência confirmada: a antiga fica inativa (nunca apagada), por contingência.
    """

    PRINCIPAL = "principal"
    APENSO = "apenso"
    DEMANDA = "demanda"
    PARECER = "parecer"
    COMPLEMENTO = "complemento"
    TIPO_CHOICES = [
        (PRINCIPAL, "Processo principal"),
        (APENSO, "Apenso (demanda juntada ao processo principal)"),
        (DEMANDA, "Demanda recebida"),
        (PARECER, "Parecer do Conselho Fiscal"),
        (COMPLEMENTO, "Documento complementar"),
    ]

    content_type = models.ForeignKey(ContentType, on_delete=models.PROTECT)
    object_id = models.PositiveBigIntegerField()
    objeto = GenericForeignKey("content_type", "object_id")
    sistema = models.CharField(max_length=40)
    tipo = models.CharField(max_length=20, choices=TIPO_CHOICES)
    identificador = models.CharField("Id no sistema externo", max_length=120)
    protocolo = models.CharField("Protocolo", max_length=120, blank=True, default="")
    url = models.URLField(blank=True, default="")
    ativa = models.BooleanField(default=True)
    confirmada_em = models.DateTimeField(null=True, blank=True)
    hash_registrado = models.CharField(max_length=64, blank=True, default="")
    criada_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Referência externa"
        verbose_name_plural = "Referências externas"
        ordering = ["-criada_em"]
        indexes = [models.Index(fields=["content_type", "object_id"])]
        constraints = [
            models.UniqueConstraint(fields=["sistema", "tipo", "identificador"],
                                    name="referencia_externa_unica_no_sistema"),
            models.UniqueConstraint(fields=["content_type", "object_id", "sistema", "tipo"],
                                    condition=Q(ativa=True) & Q(tipo__in=["principal", "parecer"]),
                                    name="referencia_externa_principal_unica_por_objeto"),
        ]

    def __str__(self):
        return f"{self.sistema}:{self.protocolo or self.identificador} ({self.get_tipo_display()})"

    @classmethod
    def do_objeto(cls, obj, *, tipo=None, sistema=None, ativas=True):
        qs = cls.objects.filter(content_type=ContentType.objects.get_for_model(obj), object_id=obj.pk)
        if ativas:
            qs = qs.filter(ativa=True)
        if tipo:
            qs = qs.filter(tipo=tipo)
        if sistema:
            qs = qs.filter(sistema=sistema)
        return qs


class EnvioExterno(models.Model):
    """Fila de saída: o efeito grava o envio na transação; o envio pela rede vem depois (e se repete)."""

    REGISTRO = "registro"
    APENSO = "apenso"
    ACEITE = "aceite"
    DEVOLUCAO = "devolucao"
    COMPLEMENTO = "complemento"
    PARECER = "parecer"
    EVENTO_CHOICES = [
        (REGISTRO, "Registro do processo"),
        (APENSO, "Apenso de demanda ao processo principal"),
        (ACEITE, "Aceite da demanda (aviso à origem)"),
        (DEVOLUCAO, "Devolução da demanda (aviso à origem)"),
        (COMPLEMENTO, "Documento complementar"),
        (PARECER, "Parecer do Conselho Fiscal"),
    ]
    PENDENTE = "pendente"
    ENVIADO = "enviado"
    ERRO = "erro"
    DESISTIDO = "desistido"
    SITUACAO_CHOICES = [(PENDENTE, "Pendente"), (ENVIADO, "Enviado"), (ERRO, "Erro"), (DESISTIDO, "Desistido")]

    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    content_type = models.ForeignKey(ContentType, on_delete=models.PROTECT)
    object_id = models.PositiveBigIntegerField()
    objeto = GenericForeignKey("content_type", "object_id")
    sistema = models.CharField(max_length=40)
    evento = models.CharField(max_length=20, choices=EVENTO_CHOICES)
    payload = models.JSONField(default=dict, blank=True)
    situacao = models.CharField(max_length=12, choices=SITUACAO_CHOICES, default=PENDENTE, db_index=True)
    tentativas = models.PositiveIntegerField(default=0)
    proxima_tentativa = models.DateTimeField(null=True, blank=True)
    ultimo_erro = models.TextField(blank=True, default="")
    resposta = models.JSONField(default=dict, blank=True)
    criado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
                                   related_name="envios_externos")
    criado_em = models.DateTimeField(auto_now_add=True, db_index=True)
    enviado_em = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "Envio ao sistema externo"
        verbose_name_plural = "Envios ao sistema externo"
        ordering = ["-criado_em", "-id"]
        indexes = [models.Index(fields=["content_type", "object_id"])]
        permissions = [("pode_administrar_integracoes", "Pode administrar as integrações externas")]

    def __str__(self):
        return f"{self.get_evento_display()} #{self.object_id} ({self.get_situacao_display()})"


class RegistroSistemaFalso(models.Model):
    """Estado do ``SistemaProcessosFalso``: o "1Doc" de mentira, para testes e desenvolvimento."""

    identificador = models.CharField(max_length=40, unique=True)
    protocolo = models.CharField(max_length=40, unique=True)
    tipo = models.CharField(max_length=20, default="processo")  # processo | parecer
    situacao = models.CharField(max_length=20, default="demanda")
    assunto = models.CharField(max_length=200, blank=True, default="")
    remetente = models.CharField(max_length=200, blank=True, default="")
    setor = models.CharField(max_length=200, blank=True, default="")
    numero_gecap = models.CharField(max_length=40, blank=True, default="", db_index=True)
    metadados = models.JSONField(default=dict, blank=True)
    documentos = models.JSONField(default=list, blank=True)  # [{"id", "nome", "sha256", "conteudo_b64"}]
    historico = models.JSONField(default=list, blank=True)  # [{"evento", "quando", ...}]
    vinculado_a = models.CharField(max_length=40, blank=True, default="")
    chaves_idempotencia = models.JSONField(default=list, blank=True)
    criado_em = models.DateTimeField(auto_now_add=True)
    atualizado_em = models.DateTimeField(auto_now=True, db_index=True)

    class Meta:
        verbose_name = "Registro do sistema de processos falso"
        verbose_name_plural = "Registros do sistema de processos falso"
        ordering = ["id"]
