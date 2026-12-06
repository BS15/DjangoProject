"""Proteções do mixin ``ObjetoComWorkflow``: estado só muda pelo motor."""

import pytest
from django.core.exceptions import ValidationError

from .modelos import PedidoTeste

pytestmark = pytest.mark.django_db


def test_atribuir_estado_diretamente_e_bloqueado(novo_pedido):
    pedido = novo_pedido(descricao="x")
    pedido.estado = "aprovado"
    with pytest.raises(ValidationError, match="só muda por transição"):
        pedido.save()


def test_estado_carregado_do_banco_tambem_e_protegido(novo_pedido):
    pedido = PedidoTeste.objects.get(pk=novo_pedido(descricao="x").pk)
    pedido.estado = "aprovado"
    with pytest.raises(ValidationError):
        pedido.save()


def test_criar_com_estado_sem_iniciar_e_bloqueado(repo):
    with pytest.raises(ValidationError, match="iniciar"):
        PedidoTeste(estado="aprovado").save()


def test_salvar_outros_campos_continua_livre(novo_pedido):
    pedido = novo_pedido(descricao="x")
    pedido.descricao = "y"
    pedido.save()
    assert PedidoTeste.objects.get(pk=pedido.pk).descricao == "y"


def test_update_e_bulk_update_de_estado_bloqueados(novo_pedido):
    pedido = novo_pedido(descricao="x")
    with pytest.raises(ValidationError):
        PedidoTeste.objects.filter(pk=pedido.pk).update(estado="aprovado")
    pedido.estado = "aprovado"
    with pytest.raises(ValidationError):
        PedidoTeste.objects.bulk_update([pedido], ["estado"])
    assert PedidoTeste.objects.filter(pk=pedido.pk).update(descricao="z") == 1
