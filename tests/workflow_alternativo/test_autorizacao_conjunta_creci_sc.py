"""Overlay CRECI-SC (workflows/instalacoes/creci_sc): autorização por dois ordenadores distintos."""

import io
from pathlib import Path

import pytest
from django.conf import settings
from django.urls import reverse
from pypdf import PdfReader

from apps.pagamentos.domain_models import EstadoProcesso as S
from commons.workflow import carregador
from commons.workflow.excecoes import TransicaoBloqueada
from tests.conftest import _criar_usuario

pytestmark = pytest.mark.django_db

OVERLAY = Path(settings.BASE_DIR) / "workflows" / "instalacoes" / "creci_sc"
TERMO = "TERMO DE AUTORIZAÇÃO DE PAGAMENTO"


@pytest.fixture
def creci_sc():
    repo, falhas = carregador.carregar(dir_overlay=OVERLAY)
    assert not falhas, [str(f) for f in falhas]
    carregador.definir_repositorio(repo)
    yield repo
    carregador.definir_repositorio(None)


@pytest.fixture
def ordenadores(personas):
    presidente = personas["ordenador"].user
    presidente.first_name, presidente.last_name = "Carla", "Presidente"
    presidente.save()
    tesoureiro = _criar_usuario("tesoureiro", grupos=["ORDENADOR(A) DE DESPESA"]).user
    tesoureiro.first_name, tesoureiro.last_name = "Diego", "Tesoureiro"
    tesoureiro.save()
    return presidente, tesoureiro


def _termos(processo):
    return list(processo.documentos.filter(tipo__tipo_documento__iexact=TERMO))


def _texto(documento):
    with documento.arquivo.open("rb") as f:
        return "".join(p.extract_text() for p in PdfReader(io.BytesIO(f.read())).pages)


def test_primeira_assinatura_pela_tela_de_autorizacao(creci_sc, builder, ordenadores, client):
    presidente, _ = ordenadores
    processo = builder.em_status(S.A_PAGAR_ENVIADO_PARA_AUTORIZACAO)
    client.force_login(presidente)
    client.post(reverse("pagamentos:autorizar_pagamento_action"), {"processos_selecionados": [processo.pk]})
    processo.refresh_from_db()
    assert processo.estado == "a_pagar_aguardando_segunda_assinatura"


def test_segunda_assinatura_exige_outra_pessoa_e_gera_termo_com_as_duas(creci_sc, builder, ordenadores):
    presidente, tesoureiro = ordenadores
    processo = builder.em_status(S.A_PAGAR_ENVIADO_PARA_AUTORIZACAO)
    processo.transicionar("autorizar", presidente)
    assert len(_termos(processo)) == 1

    with pytest.raises(TransicaoBloqueada, match="Segregação de funções"):
        processo.transicionar("segunda_assinatura", presidente)

    processo.transicionar("segunda_assinatura", tesoureiro)
    processo.refresh_from_db()
    assert processo.estado == S.A_PAGAR_AUTORIZADO
    termos = _termos(processo)
    assert len(termos) == 1
    texto = _texto(termos[0])
    assert "Carla Presidente" in texto and "Diego Tesoureiro" in texto


def test_ordem_das_assinaturas_e_livre(creci_sc, builder, ordenadores):
    presidente, tesoureiro = ordenadores
    processo = builder.em_status(S.A_PAGAR_ENVIADO_PARA_AUTORIZACAO)
    processo.transicionar("autorizar", tesoureiro)
    processo.transicionar("segunda_assinatura", presidente)
    assert processo.estado == S.A_PAGAR_AUTORIZADO


def test_recusa_na_segunda_assinatura_volta_para_pendente(creci_sc, builder, ordenadores):
    presidente, tesoureiro = ordenadores
    processo = builder.em_status(S.A_PAGAR_ENVIADO_PARA_AUTORIZACAO)
    processo.transicionar("autorizar", presidente)
    processo.transicionar("recusar_segunda_assinatura", tesoureiro, justificativa="valor divergente")
    assert processo.estado == S.A_PAGAR_PENDENTE_AUTORIZACAO


def test_aguardando_segunda_assinatura_e_cancelavel_pelos_dois_caminhos(creci_sc):
    """O estado acrescentado pelo overlay entra nas origens de ``cancelar`` e de ``cancelar_por_vinculo``."""
    defn = creci_sc.obter("processo_pagamento")
    for codigo in ("cancelar", "cancelar_por_vinculo"):
        assert defn.transicoes[codigo].parte_de("a_pagar_aguardando_segunda_assinatura"), codigo

def test_painel_da_segunda_assinatura_lista_o_processo(creci_sc, builder, ordenadores, client):
    presidente, tesoureiro = ordenadores
    processo = builder.em_status(S.A_PAGAR_ENVIADO_PARA_AUTORIZACAO)
    processo.transicionar("autorizar", presidente)
    client.force_login(tesoureiro)
    html = client.get(reverse("pagamentos:painel_fluxo", kwargs={"codigo": "segunda_assinatura"})).content.decode()
    assert f"/processo/{processo.pk}/" in html or f"processos_selecionados\" value=\"{processo.pk}\"" in html
    assert "Autorizar (2ª assinatura)" in html


def test_sem_overlay_a_autorizacao_continua_simples(builder, ordenadores):
    presidente, _ = ordenadores
    processo = builder.em_status(S.A_PAGAR_ENVIADO_PARA_AUTORIZACAO)
    processo.transicionar("autorizar", presidente)
    assert processo.estado == S.A_PAGAR_AUTORIZADO
