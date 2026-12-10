"""Demanda de entrada: pedido de pagamento que chegou ao setor e ainda não é processo.

A caixa de entrada é a fila de triagem do contas a pagar. Cada demanda termina aceita (vira processo
novo ou é juntada a um processo existente, com os documentos copiados na ordem escolhida), devolvida ao
remetente com justificativa (a correção volta na mesma demanda) ou descartada.

Origem manual (e-mail, protocolo, balcão) hoje; o sistema de processos da instituição (1Doc) entra
pela mesma porta depois da integração (``origem = sistema_processos``, ``id_externo`` único).
Plano: ``docs/arquitetura/plano_integracao_sistema_processos.md``. Fluxo: ``workflows/demanda_entrada.yaml``.
"""

from __future__ import annotations

import hashlib

from django.contrib.auth.models import User
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q
from simple_history.models import HistoricalRecords

from commons.shared.file_validators import validar_arquivo_seguro
from commons.workflow.models import ObjetoComWorkflow


class Demanda(ObjetoComWorkflow):
    """Pedido de pagamento recebido pelo setor, antes de virar (ou de ser juntado a) um processo."""

    WORKFLOW = "demanda_entrada"

    ORIGEM_EMAIL = "email"
    ORIGEM_PROTOCOLO = "protocolo"
    ORIGEM_BALCAO = "balcao"
    ORIGEM_OUTRA = "outra"
    ORIGEM_SISTEMA_PROCESSOS = "sistema_processos"
    ORIGEM_CHOICES = [
        (ORIGEM_EMAIL, "E-mail"),
        (ORIGEM_PROTOCOLO, "Protocolo (papel)"),
        (ORIGEM_BALCAO, "Entregue no setor"),
        (ORIGEM_OUTRA, "Outra"),
        (ORIGEM_SISTEMA_PROCESSOS, "Sistema de processos (integração)"),
    ]
    ORIGENS_MANUAIS = ORIGEM_CHOICES[:-1]  # todas menos a da integração (última)

    origem = models.CharField("Origem", max_length=30, choices=ORIGEM_CHOICES, default=ORIGEM_EMAIL)
    # Identificação no sistema de origem (protocolo em papel, id do 1Doc...). Única por origem quando informada.
    id_externo = models.CharField("Identificador na origem", max_length=100, blank=True, default="")
    protocolo_externo = models.CharField("Nº de protocolo", max_length=100, blank=True, default="")

    remetente_nome = models.CharField("Remetente", max_length=200)
    remetente_contato = models.CharField("Contato do remetente", max_length=200, blank=True, default="",
                                         help_text="E-mail, setor ou telefone para a devolução.")
    assunto = models.CharField("Assunto", max_length=200)
    descricao = models.TextField("Observações", blank=True, default="")
    recebida_em = models.DateField("Recebida em")

    # Dados informados (ou conferidos na triagem); sugerem a capa do processo.
    credor = models.ForeignKey("cadastros.Credor", on_delete=models.PROTECT, null=True, blank=True,
                               related_name="demandas", verbose_name="Credor")
    tipo_pagamento = models.ForeignKey("pagamentos.TiposPagamento", on_delete=models.PROTECT, null=True,
                                       blank=True, verbose_name="Tipo de pagamento")
    subtipo_pagamento = models.ForeignKey("pagamentos.SubtiposPagamento", on_delete=models.PROTECT, null=True,
                                          blank=True, verbose_name="Subtipo")
    numero_documento = models.CharField("Nº da nota/fatura", max_length=50, blank=True, default="")
    valor_informado = models.DecimalField("Valor informado", max_digits=15, decimal_places=2, null=True,
                                          blank=True, validators=[MinValueValidator(0)])
    vencimento_informado = models.DateField("Vencimento informado", null=True, blank=True)

    # Resultado da triagem.
    processo = models.ForeignKey("pagamentos.Processo", on_delete=models.PROTECT, null=True, blank=True,
                                 related_name="demandas", verbose_name="Processo")
    juntada = models.BooleanField("Juntada a processo existente", default=False)
    responsavel = models.ForeignKey(User, on_delete=models.PROTECT, null=True, blank=True,
                                    related_name="demandas_em_triagem", verbose_name="Responsável pela triagem")
    reenvios = models.PositiveIntegerField("Reenvios após devolução", default=0)

    # Triagem assistida (fase futura): campos extraídos dos documentos, sempre conferidos por pessoa.
    dados_extraidos = models.JSONField(default=dict, blank=True)

    criado_por = models.ForeignKey(User, on_delete=models.PROTECT, null=True, blank=True,
                                   related_name="demandas_registradas")
    criado_em = models.DateTimeField(auto_now_add=True)
    history = HistoricalRecords()

    class Meta:
        verbose_name = "Demanda"
        verbose_name_plural = "Demandas"
        ordering = ["-recebida_em", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["origem", "id_externo"], condition=~Q(id_externo=""), name="demanda_unica_por_origem",
            ),
        ]
        permissions = [
            ("pode_visualizar_demandas", "Pode consultar a caixa de entrada de demandas"),
            ("pode_triar_demandas", "Pode registrar, aceitar, devolver e descartar demandas"),
        ]

    def __str__(self):
        return f"Demanda #{self.pk} — {self.assunto}"

    @property
    def ultima_devolucao(self):
        """Última transição de devolução (justificativa e data), para mostrar ao reenviar."""
        from commons.workflow.models import TransicaoRegistro

        return TransicaoRegistro.do_objeto(self).filter(transicao="devolver").order_by("-criado_em").first()


def calcular_hash(arquivo) -> str:
    """SHA-256 do conteúdo do arquivo (sem alterar a posição de leitura do chamador)."""
    digest = hashlib.sha256()
    posicao = arquivo.tell() if hasattr(arquivo, "tell") else None
    if hasattr(arquivo, "seek"):
        arquivo.seek(0)
    for bloco in arquivo.chunks() if hasattr(arquivo, "chunks") else iter(lambda: arquivo.read(65536), b""):
        digest.update(bloco)
    if posicao is not None and hasattr(arquivo, "seek"):
        arquivo.seek(posicao)
    return digest.hexdigest()


class DocumentoDemanda(models.Model):
    """Arquivo recebido com a demanda. Fica com ela para sempre; ao aceitar, é copiado para o processo."""

    demanda = models.ForeignKey(Demanda, on_delete=models.CASCADE, related_name="documentos")
    arquivo = models.FileField(upload_to="demandas/%Y/%m/", validators=[validar_arquivo_seguro])
    nome_original = models.CharField(max_length=255, blank=True, default="")
    ordem = models.PositiveIntegerField(default=1)
    # Tipo com que entra no processo (vazio: tipo padrão "DOCUMENTO RECEBIDO").
    tipo = models.ForeignKey("pagamentos.TiposDocumento", on_delete=models.PROTECT, null=True, blank=True,
                             verbose_name="Tipo no processo")
    incluir = models.BooleanField("Copiar para o processo", default=True,
                                  help_text="Desmarque o que não deve ir para o processo (ex.: versão substituída).")
    hash_sha256 = models.CharField(max_length=64, db_index=True, blank=True, default="")
    rodada = models.PositiveIntegerField("Envio", default=0, help_text="0 = envio original; 1, 2... = reenvios.")
    # Cópia criada no processo ao aceitar (rastreia que é o mesmo arquivo recebido; mesmo hash).
    documento_processo = models.ForeignKey("pagamentos.DocumentoProcesso", on_delete=models.SET_NULL, null=True,
                                           blank=True, related_name="origem_demanda")
    enviado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["ordem", "id"]
        verbose_name = "Documento da demanda"
        verbose_name_plural = "Documentos da demanda"

    def __str__(self):
        return self.nome_original or self.arquivo.name

    def save(self, *args, **kwargs):
        if self.arquivo and not self.hash_sha256:
            self.hash_sha256 = calcular_hash(self.arquivo)
        if self.arquivo and not self.nome_original:
            self.nome_original = (getattr(self.arquivo, "name", "") or "").rsplit("/", 1)[-1][:255]
        super().save(*args, **kwargs)
