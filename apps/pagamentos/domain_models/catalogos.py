"""Catálogos e tabelas parametrizadoras do fluxo financeiro.

Este módulo define modelos de catálogos e tabelas de apoio do domínio de fluxo financeiro.
Inclui tabelas de status, tipos de pagamento, documentos e pendências utilizadas nos processos financeiros e documentais.
"""

from django.db import models


class StatusOpcoesPendencia(models.Model):
    """Catálogo de status aplicáveis às pendências."""
    opcao_status = models.CharField(max_length=100, unique=True)
    ativo = models.BooleanField(default=True)
    def __str__(self):
        """Retorna o nome do status."""
        return f"{self.opcao_status}"

class OpcoesEtiqueta(models.Model):
    """Etiquetas administrativas usadas para classificação de processos."""
    opcao_etiqueta = models.CharField(max_length=100, unique=True)
    ativo = models.BooleanField(default=True)
    def __str__(self):
        """Retorna o nome da etiqueta."""
        return f"{self.opcao_etiqueta}"

class FormasPagamento(models.Model):
    """Formas de pagamento aceitas no fluxo financeiro."""
    forma_pagamento = models.CharField(max_length=100, unique=True)
    ativo = models.BooleanField(default=True)
    def __str__(self):
        """Retorna o nome da forma de pagamento."""
        return f"{self.forma_pagamento}"

class TiposPagamento(models.Model):
    """Tipos de pagamento utilizados para agrupar regras de negócio."""
    tipo_pagamento = models.CharField(max_length=100, unique=True)
    ativo = models.BooleanField(default=True)
    def __str__(self):
        """Retorna o nome do tipo de pagamento."""
        return f"{self.tipo_pagamento}"

class SubtiposPagamento(models.Model):
    """Subdivisão de um tipo de pagamento (ex.: REMUNERAÇÃO → Férias), com documentos próprios."""
    tipo_pagamento = models.ForeignKey(
        "TiposPagamento", on_delete=models.PROTECT, related_name="subtipos"
    )
    subtipo_pagamento = models.CharField(max_length=100)
    ativo = models.BooleanField(default=True)
    class Meta:
        ordering = ["tipo_pagamento__tipo_pagamento", "subtipo_pagamento"]
        constraints = [
            models.UniqueConstraint(
                fields=["tipo_pagamento", "subtipo_pagamento"],
                name="unique_subtipo_por_tipo_pagamento",
            )
        ]
    def __str__(self):
        """Retorna o nome do subtipo."""
        return f"{self.subtipo_pagamento}"

class TiposDocumento(models.Model):
    """Tipos documentais por contexto de pagamento.

    Sem tipo: documento geral, oferecido a qualquer processo. Com tipo e sem subtipo: oferecido
    a todo processo do tipo. Com subtipo: oferecido só aos processos daquele subtipo.
    """
    tipo_pagamento = models.ForeignKey("TiposPagamento", on_delete=models.PROTECT, blank=True, null=True)
    subtipo_pagamento = models.ForeignKey(
        "SubtiposPagamento", on_delete=models.PROTECT, blank=True, null=True, related_name="tipos_documento"
    )
    tipo_documento = models.CharField(max_length=100)
    ativo = models.BooleanField(default=True)
    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["tipo_documento", "tipo_pagamento", "subtipo_pagamento"],
                name="unique_documento_por_pagamento",
            )
        ]
    def clean(self):
        """Exige que o subtipo pertença ao tipo de pagamento informado."""
        from django.core.exceptions import ValidationError

        if self.subtipo_pagamento_id:
            subtipo = self.subtipo_pagamento
            if self.tipo_pagamento_id and self.tipo_pagamento_id != subtipo.tipo_pagamento_id:
                raise ValidationError(
                    {"subtipo_pagamento": "O subtipo não pertence ao tipo de pagamento informado."}
                )
            self.tipo_pagamento_id = subtipo.tipo_pagamento_id
    def __str__(self):
        """Retorna tipo e pagamento para identificação no admin."""
        if self.subtipo_pagamento:
            return f"{self.tipo_documento} ({self.tipo_pagamento} / {self.subtipo_pagamento})"
        if self.tipo_pagamento:
            return f"{self.tipo_documento} ({self.tipo_pagamento})"
        return f"{self.tipo_documento} (Geral)"

class TiposPendencia(models.Model):
    """Tipos de pendências operacionais/documentais do processo."""
    tipo_pendencia = models.CharField(max_length=100, unique=True)
    ativo = models.BooleanField(default=True)
    def __str__(self):
        """Retorna o nome do tipo de pendência."""
        return f"{self.tipo_pendencia}"
