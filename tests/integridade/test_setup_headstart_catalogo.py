"""Catálogo e grupos semeados pelo setup_headstart que a simulação de setores mostrou faltar."""

import io

import pytest
from django.contrib.auth.models import Group
from django.core.management import call_command

from apps.pagamentos.domain_models import TiposDeDocumento

CERTIDOES = "CERTIDÕES DE REGULARIDADE (CND FEDERAL, CRF/FGTS, CNDT)"


@pytest.fixture
def headstart(db):
    call_command("setup_headstart", stdout=io.StringIO())


def test_grupo_fiscal_de_contrato_existe_com_permissao_de_ateste(headstart):
    grupo = Group.objects.get(name="FISCAL DE CONTRATO")
    perms = {f"{p.content_type.app_label}.{p.codename}" for p in grupo.permissions.all()}
    assert perms == {"pagamentos.pode_atestar_liquidacao"}


@pytest.mark.parametrize("tipo", ["CONTAS FIXAS", "COMPRAS EVENTUAIS"])
def test_certidoes_de_regularidade_no_catalogo(headstart, tipo):
    assert TiposDeDocumento.objects.filter(
        tipo_pagamento__tipo_pagamento=tipo, subtipo_pagamento__isnull=True, tipo_documento=CERTIDOES, ativo=True
    ).exists()
