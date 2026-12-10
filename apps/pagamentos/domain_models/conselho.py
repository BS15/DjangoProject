"""Conselho Fiscal com vários membros: mandatos, relatoria e análise de cada processo da pauta.

O conselho tem N membros com mandato. Os processos da pauta de uma reunião são distribuídos entre
eles (relator), sem nunca entregar a um conselheiro um processo em que ele é beneficiário
(impedimento). Cada relator registra a análise dos seus processos; a reunião só é concluída com todos
analisados. Plano: ``docs/arquitetura/plano_integracao_sistema_processos.md`` (seções 7.2, 7.3 e 7.8).
"""

from __future__ import annotations

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone
from simple_history.models import HistoricalRecords


class MembroConselhoFiscalQuerySet(models.QuerySet):
    def vigentes(self, data=None):
        """Membros ativos com mandato que cobre ``data`` (padrão: hoje)."""
        data = data or timezone.localdate()
        return self.filter(ativo=True, inicio_mandato__lte=data).filter(
            models.Q(fim_mandato__isnull=True) | models.Q(fim_mandato__gte=data)
        )


class MembroConselhoFiscal(models.Model):
    """Conselheiro(a) fiscal com mandato. Só membro vigente relata e registra análise."""

    PRESIDENTE = "presidente"
    TITULAR = "titular"
    SUPLENTE = "suplente"
    FUNCAO_CHOICES = [(PRESIDENTE, "Presidente"), (TITULAR, "Titular"), (SUPLENTE, "Suplente")]

    usuario = models.ForeignKey(User, on_delete=models.PROTECT, related_name="mandatos_conselho_fiscal")
    funcao = models.CharField("Função", max_length=20, choices=FUNCAO_CHOICES, default=TITULAR)
    inicio_mandato = models.DateField("Início do mandato")
    fim_mandato = models.DateField("Fim do mandato", null=True, blank=True)
    ativo = models.BooleanField("Ativo", default=True)
    # Suplente só entra na distribuição quando convocado (substituindo um titular).
    participa_distribuicao = models.BooleanField(
        "Recebe processos na distribuição", default=True,
        help_text="Desmarque para suplente não convocado ou membro afastado.",
    )
    history = HistoricalRecords()

    objects = MembroConselhoFiscalQuerySet.as_manager()

    class Meta:
        verbose_name = "Membro do Conselho Fiscal"
        verbose_name_plural = "Membros do Conselho Fiscal"
        ordering = ["-ativo", "funcao", "usuario__first_name", "usuario__username"]

    def __str__(self):
        nome = self.usuario.get_full_name() or self.usuario.username
        return f"{nome} ({self.get_funcao_display()})"

    def clean(self):
        if self.fim_mandato and self.inicio_mandato and self.fim_mandato < self.inicio_mandato:
            raise ValidationError({"fim_mandato": "O fim do mandato não pode ser anterior ao início."})

    def vigente_em(self, data=None) -> bool:
        data = data or timezone.localdate()
        return bool(self.ativo and self.inicio_mandato <= data and (self.fim_mandato is None or self.fim_mandato >= data))


class AnaliseConselho(models.Model):
    """Análise de um processo da pauta por seu relator: a prova de que foi disponibilizado e apreciado."""

    PENDENTE = "pendente"
    SEM_RESSALVAS = "sem_ressalvas"
    COM_RESSALVA = "com_ressalva"
    DILIGENCIA = "diligencia"
    SITUACAO_CHOICES = [
        (PENDENTE, "Pendente"),
        (SEM_RESSALVAS, "Sem ressalvas"),
        (COM_RESSALVA, "Com ressalva"),
        (DILIGENCIA, "Diligência (aguarda esclarecimento)"),
    ]
    SITUACOES_CONCLUSIVAS = (SEM_RESSALVAS, COM_RESSALVA)

    reuniao = models.ForeignKey("pagamentos.ReuniaoConselhoFiscal", on_delete=models.CASCADE, related_name="analises")
    processo = models.ForeignKey("pagamentos.Processo", on_delete=models.CASCADE, related_name="analises_conselho")
    relator = models.ForeignKey(MembroConselhoFiscal, on_delete=models.PROTECT, null=True, blank=True,
                                related_name="analises")
    situacao = models.CharField("Situação", max_length=20, choices=SITUACAO_CHOICES, default=PENDENTE)
    observacao = models.TextField("Observação", blank=True, default="")
    analisado_por = models.ForeignKey(User, on_delete=models.PROTECT, null=True, blank=True,
                                      related_name="analises_conselho_registradas")
    analisado_em = models.DateTimeField(null=True, blank=True)
    # Evidência de que o relator abriu o processo (primeira e última vez).
    aberto_pela_primeira_vez_em = models.DateTimeField(null=True, blank=True)
    aberto_por_ultimo_em = models.DateTimeField(null=True, blank=True)
    # Painel por risco: pontuação, motivos ([{"codigo", "descricao", "peso"}]) e seleção para análise.
    pontuacao_risco = models.PositiveIntegerField("Pontuação de risco", default=0)
    motivos_risco = models.JSONField("Motivos do risco", default=list, blank=True)
    selecionada = models.BooleanField(
        "Selecionada para análise", default=True,
        help_text="No modo integral, sempre. No modo risco, pontuação acima do corte ou sorteada na amostra.",
    )
    MOTIVO_INTEGRAL = "integral"
    MOTIVO_RISCO = "risco"
    MOTIVO_AMOSTRA = "amostra"
    MOTIVO_FORA_AMOSTRA = "fora_amostra"
    MOTIVO_SELECAO_CHOICES = [
        (MOTIVO_INTEGRAL, "Revisão integral"),
        (MOTIVO_RISCO, "Pontuação de risco acima do corte"),
        (MOTIVO_AMOSTRA, "Sorteado na amostra"),
        (MOTIVO_FORA_AMOSTRA, "Fora da amostra"),
    ]
    motivo_selecao = models.CharField(max_length=20, choices=MOTIVO_SELECAO_CHOICES, default=MOTIVO_INTEGRAL)
    history = HistoricalRecords()

    class Meta:
        verbose_name = "Análise do Conselho Fiscal"
        verbose_name_plural = "Análises do Conselho Fiscal"
        ordering = ["reuniao", "relator", "processo__data_pagamento", "processo_id"]
        constraints = [
            models.UniqueConstraint(fields=["reuniao", "processo"], name="analise_conselho_unica_por_reuniao"),
        ]

    def __str__(self):
        return f"Análise do processo #{self.processo_id} na reunião {self.reuniao_id} ({self.get_situacao_display()})"

    @property
    def concluida(self) -> bool:
        return self.situacao in self.SITUACOES_CONCLUSIVAS

    @property
    def resolvida(self) -> bool:
        """Conta para os 100%: analisada de forma conclusiva, ou fora da amostra (modo risco)."""
        return self.concluida or not self.selecionada
