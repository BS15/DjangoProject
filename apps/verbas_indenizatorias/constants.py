"""Códigos dos estados das verbas indenizatórias (workflow ``verba_indenizatoria``).

O valor é o código gravado em ``estado``; o rótulo é o de ``workflows/verba_indenizatoria.yaml``.
``tests/integridade/test_workflow_verbas.py`` mantém os dois iguais.
"""

from django.db import models


class EstadoVerba(models.TextChoices):
    RASCUNHO = "rascunho", "RASCUNHO"
    SOLICITADA = "solicitada", "SOLICITADA"
    APROVADA = "aprovada", "APROVADA"
    REVISADA = "revisada", "REVISADA"
    ENVIADA_PAGAMENTO = "enviada_pagamento", "ENVIADA PARA PAGAMENTO"
    PAGA = "paga", "PAGA"
    REJEITADA = "rejeitada", "REJEITADA"
    CANCELADO = "cancelado", "CANCELADO / ANULADO"


__all__ = ["EstadoVerba"]
