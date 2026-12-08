"""Catálogo de tipos de pagamento e documentos semeado pelo ``setup_headstart``."""

import io

import pytest
from django.core.management import call_command

from apps.pagamentos.domain_models import (
    SubtiposPagamento,
    TiposDeDocumento,
    TiposDePagamento,
)
from commons.management.commands.setup_headstart import (
    DOCUMENTOS_GERAIS_CANONICOS,
    DOCUMENTOS_POR_TIPO_CANONICOS,
    SUBTIPOS_PAGAMENTO_CANONICOS,
    TIPOS_PAGAMENTO_CANONICOS,
)

pytestmark = pytest.mark.django_db


def _rodar():
    call_command("setup_headstart", stdout=io.StringIO())


def test_cria_todos_os_tipos_canonicos():
    _rodar()
    nomes = set(TiposDePagamento.objects.filter(ativo=True).values_list("tipo_pagamento", flat=True))
    assert set(TIPOS_PAGAMENTO_CANONICOS) <= nomes


def test_tipos_novos_nao_disparam_regras_por_substring():
    """validators.py aplica regras a qualquer nome com "IMPOSTO" ou "SUPRIMENTO"."""
    legados = {"IMPOSTOS", "SUPRIMENTO DE FUNDOS"}
    for nome in TIPOS_PAGAMENTO_CANONICOS:
        if nome in legados:
            continue
        assert "IMPOSTO" not in nome
        assert "SUPRIMENTO" not in nome


def test_documentos_por_tipo_vinculados_ao_tipo():
    _rodar()
    for nome_tipo, documentos in DOCUMENTOS_POR_TIPO_CANONICOS.items():
        vinculados = set(
            TiposDeDocumento.objects.filter(
                tipo_pagamento__tipo_pagamento=nome_tipo, subtipo_pagamento__isnull=True, ativo=True
            ).values_list("tipo_documento", flat=True)
        )
        assert set(documentos) <= vinculados, nome_tipo


def test_subtipos_e_seus_documentos():
    _rodar()
    for nome_tipo, subtipos in SUBTIPOS_PAGAMENTO_CANONICOS.items():
        assert nome_tipo in TIPOS_PAGAMENTO_CANONICOS
        for nome_subtipo, documentos in subtipos.items():
            subtipo = SubtiposPagamento.objects.get(
                tipo_pagamento__tipo_pagamento=nome_tipo, subtipo_pagamento=nome_subtipo, ativo=True
            )
            vinculados = set(subtipo.tipos_documento.filter(ativo=True).values_list("tipo_documento", flat=True))
            assert set(documentos) == vinculados, (nome_tipo, nome_subtipo)
            assert all(d.tipo_pagamento_id == subtipo.tipo_pagamento_id for d in subtipo.tipos_documento.all())


def test_documentos_gerais_existem_uma_unica_vez_e_sem_tipo():
    """O código busca esses nomes com get_or_create(tipo_documento__iexact=...) sem filtrar tipo."""
    _rodar()
    for nome in DOCUMENTOS_GERAIS_CANONICOS:
        registros = TiposDeDocumento.objects.filter(tipo_documento__iexact=nome)
        assert registros.count() == 1, nome
        assert registros.get().tipo_pagamento_id is None


def test_documentos_gerais_nao_se_repetem_nas_listas_por_tipo_ou_subtipo():
    listas = list(DOCUMENTOS_POR_TIPO_CANONICOS.values()) + [
        docs for subtipos in SUBTIPOS_PAGAMENTO_CANONICOS.values() for docs in subtipos.values()
    ]
    for documentos in listas:
        assert not set(documentos) & set(DOCUMENTOS_GERAIS_CANONICOS)


def test_documento_geral_ligado_a_tipo_vira_geral_e_duplicata_sai():
    _rodar()
    contas_fixas = TiposDePagamento.objects.get(tipo_pagamento="CONTAS FIXAS")
    TiposDeDocumento.objects.create(tipo_pagamento=contas_fixas, tipo_documento="Nota Fiscal (NF)")

    _rodar()

    registros = TiposDeDocumento.objects.filter(tipo_documento__iexact="NOTA FISCAL (NF)")
    assert registros.count() == 1
    assert registros.get().tipo_pagamento_id is None


def test_idempotente():
    _rodar()
    tipos = TiposDePagamento.objects.count()
    subtipos = SubtiposPagamento.objects.count()
    docs = TiposDeDocumento.objects.count()
    _rodar()
    assert TiposDePagamento.objects.count() == tipos
    assert SubtiposPagamento.objects.count() == subtipos
    assert TiposDeDocumento.objects.count() == docs


def test_subtipos_de_iss_vem_da_configuracao_da_instalacao(settings):
    """O código base não semeia municípios: cada "ISS - <município>" vem de IMPOSTOS_MUNICIPIOS_ISS."""
    settings.IMPOSTOS_MUNICIPIOS_ISS = []
    _rodar()
    iss = SubtiposPagamento.objects.filter(tipo_pagamento__tipo_pagamento="IMPOSTOS",
                                           subtipo_pagamento__startswith="ISS - ")
    assert not iss.exists()

    settings.IMPOSTOS_MUNICIPIOS_ISS = ["Florianópolis", "São José"]
    _rodar()
    assert set(iss.values_list("subtipo_pagamento", flat=True)) == {"ISS - FLORIANÓPOLIS", "ISS - SÃO JOSÉ"}

