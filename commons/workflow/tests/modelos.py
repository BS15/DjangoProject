"""Modelos usados apenas pelos testes do motor (tabelas criadas em conftest, fora das migrações)."""

from django.db import models

from commons.workflow.models import ObjetoComWorkflow


class PedidoTeste(ObjetoComWorkflow):
    WORKFLOW = "pedido_teste"

    descricao = models.CharField(max_length=100, blank=True)
    valor = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    observacao = models.CharField(max_length=100, blank=True)
    urgente = models.BooleanField(default=False)

    class Meta:
        app_label = "workflow_testes"


class ItemTeste(models.Model):
    pedido = models.ForeignKey(PedidoTeste, on_delete=models.CASCADE, related_name="itens")
    nome = models.CharField(max_length=30)
    valor = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    conferido = models.BooleanField(default=False)

    class Meta:
        app_label = "workflow_testes"

    def __str__(self):
        return self.nome
