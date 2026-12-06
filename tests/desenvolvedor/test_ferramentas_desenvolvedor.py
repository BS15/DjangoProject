"""Ferramentas de desenvolvedor: telas abrem e o gerador produz dados coerentes com os fluxos.

Rotas montadas apenas com DEBUG=True; aqui usamos um URLconf que as monta explicitamente.
"""

import pytest
from django.test import Client
from django.urls import reverse

pytest.importorskip("faker", reason="Faker vem de requirements-dev.txt")

from apps.pagamentos.domain_models import STATUS_PROCESSO_PRE_AUTORIZACAO
from apps.verbas_indenizatorias.constants import (
    STATUS_VERBA_APROVADA,
    STATUS_VERBA_RASCUNHO,
    STATUS_VERBA_REVISADA,
    STATUS_VERBA_SOLICITADA,
)
from apps.verbas_indenizatorias.models import Diaria

pytestmark = [pytest.mark.django_db, pytest.mark.urls("tests.desenvolvedor.urls_debug")]


@pytest.fixture
def admin_client(personas, tmp_path, monkeypatch):
    from apps.desenvolvedor import views_desenvolvedor

    monkeypatch.setattr(views_desenvolvedor, "_CREDENCIAIS_USUARIOS_TESTE_PATH", tmp_path / "credenciais.txt")
    client = Client(raise_request_exception=False)
    client.force_login(personas["admin"].user)
    return client


@pytest.mark.parametrize(
    "nome",
    [
        "desenvolvedor:gerar_dados_fake_list",
        "desenvolvedor:permissoes_dev_list",
        "desenvolvedor:api_permissoes_dev",
        "desenvolvedor:teste_pdfs_list",
    ],
)
def test_telas_de_desenvolvedor_abrem(nome, admin_client):
    resposta = admin_client.get(reverse(nome))
    assert resposta.status_code == 200


def test_sidebar_exibe_ferramentas_de_desenvolvedor(admin_client):
    html = admin_client.get(reverse("pagamentos:home_detail")).content.decode()
    for nome in ("gerar_dados_fake_list", "teste_pdfs_list", "permissoes_dev_list"):
        assert reverse(f"desenvolvedor:{nome}") in html


def test_pdf_dummy_exige_post(admin_client):
    resposta = admin_client.get(reverse("desenvolvedor:gerar_dummy_pdf_action", args=[1]))
    assert resposta.status_code == 405


def test_gerador_cria_diarias_coerentes_com_o_fluxo(admin_client):
    resposta = admin_client.post(
        reverse("desenvolvedor:gerar_dados_fake_list"),
        {"n_processos": 15, "n_documentos": 0, "n_retencoes": 0, "n_diarias": 12},
    )
    assert resposta.status_code == 200

    diarias = list(Diaria.objects.select_related("status", "processo__status", "processo__tipo_pagamento"))
    # Nenhuma diária é perdida por validação de domínio.
    assert len(diarias) == 12
    pre_autorizacao = {s.value for s in STATUS_PROCESSO_PRE_AUTORIZACAO}
    for d in diarias:
        status = d.status.status_choice
        if d.processo_id:
            # Vinculada a partir de REVISADA: o vínculo leva a diária a ENVIADA PARA PAGAMENTO.
            assert status == "ENVIADA PARA PAGAMENTO"
            assert d.autorizada is True
            assert d.processo.status.opcao_status in pre_autorizacao
            assert d.processo.tipo_pagamento.tipo_pagamento == "VERBAS INDENIZATÓRIAS"
        else:
            assert status in {
                STATUS_VERBA_RASCUNHO, STATUS_VERBA_SOLICITADA, STATUS_VERBA_APROVADA, STATUS_VERBA_REVISADA,
            }
            assert d.autorizada == (status in {STATUS_VERBA_APROVADA, STATUS_VERBA_REVISADA})
