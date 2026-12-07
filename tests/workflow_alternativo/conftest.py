"""Fixtures dos testes de configurabilidade com workflows alternativos de processo."""

import uuid
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import Client

from apps.cadastros.models import Credor
from apps.pagamentos.domain_models import FormasDePagamento, Processo, TiposDePagamento
from commons.workflow import carregador
from commons.workflow.carga import posicionar

from .cenarios import montar


@pytest.fixture(autouse=True)
def _isolamento(settings, tmp_path):
    """MEDIA em diretório temporário e repositório de workflows restaurado ao fim de cada teste."""
    settings.MEDIA_ROOT = str(tmp_path)
    yield
    carregador.definir_repositorio(None)


@pytest.fixture
def usar_cenario():
    """Instala o cenário como repositório da instalação (``None`` = definições do repositório)."""
    def instalar(cenario):
        if cenario is None:
            carregador.definir_repositorio(None)
            return carregador.repositorio()
        repo, falhas = montar(cenario)
        assert not falhas, [str(f) for f in falhas]
        carregador.definir_repositorio(repo)
        return repo
    return instalar


@pytest.fixture
def novo_processo(db):
    def criar(estado, *, valor="100", extraorcamentario=False):
        credor = Credor.objects.create(
            nome=f"Credor {uuid.uuid4().hex[:6]}", cpf_cnpj=f"{uuid.uuid4().int % 10**11:011d}", tipo="PF",
        )
        processo = Processo(
            credor=credor, valor_bruto=Decimal(valor), valor_liquido=Decimal(valor),
            extraorcamentario=extraorcamentario,
            forma_pagamento=FormasDePagamento.objects.create(forma_pagamento=f"PIX-{uuid.uuid4().hex[:6]}"),
            tipo_pagamento=TiposDePagamento.objects.create(tipo_pagamento=f"SERVICO-{uuid.uuid4().hex[:6]}"),
        )
        return posicionar(processo, estado)
    return criar


@pytest.fixture
def superusuario(db):
    return get_user_model().objects.create_superuser(f"su_{uuid.uuid4().hex[:6]}", "su@example.com", "x")


@pytest.fixture
def usuario_em_grupos(db):
    """Usuário só com grupos (sem permissão Django): é assim que papéis novos chegam pelo YAML."""
    def criar(*grupos):
        usuario = get_user_model().objects.create_user(f"u_{uuid.uuid4().hex[:6]}", password="x")
        for nome in grupos:
            usuario.groups.add(Group.objects.get_or_create(name=nome)[0])
        return get_user_model().objects.get(pk=usuario.pk)
    return criar


@pytest.fixture
def cliente():
    def logar(usuario, *, levantar=True):
        c = Client(raise_request_exception=levantar)
        c.force_login(usuario)
        return c
    return logar
