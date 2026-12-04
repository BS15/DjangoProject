"""Smoke test de telas: toda página GET abre sem erro de servidor.

Substitui o "clicar em tudo" manual: um superusuário (que passa em qualquer
``@permission_required``) abre cada painel/listagem/spoke; HTTP 5xx indica
quebra de template, NoReverseMatch, query inválida etc.
"""

import pytest
from django.test import Client
from django.urls import reverse

from apps.pagamentos.domain_models import ProcessoStatus
from tests.conftest import ESTEIRA_FELIZ
from tests.integridade.rotas import todas_rotas

pytestmark = [pytest.mark.integridade, pytest.mark.django_db]

PAGINAS_SEM_PARAMETRO = [r for r in todas_rotas() if not r.parametros and not r.eh_action and "api" not in r.nome]

# nome da rota -> BUG-ID (preenchido na triagem)
PAGINAS_QUEBRADAS_CONHECIDAS = {
    "pagamentos:contas_a_pagar_list": "BUG-001",
    "pagamentos:reunioes_list": "BUG-017",
    "verbas_indenizatorias:importar_diarias_detail": "BUG-002",
    "cadastros:template_csv_credores": "BUG-022",
    "desenvolvedor:gerar_dados_fake_list": "BUG-022",
}
DETALHES_QUEBRADOS_CONHECIDOS = {  # (rota, status|"*") -> BUG-ID
    # Status editáveis renderizam os botões que usam as rotas inexistentes; pós-pagamento é só leitura.
    ("pagamentos:processo_fiscais_detail", "A EMPENHAR"): "BUG-052",
    ("pagamentos:processo_fiscais_detail", "A PAGAR - PENDENTE AUTORIZAÇÃO"): "BUG-052",
}


@pytest.fixture
def admin_client(personas):
    client = Client(raise_request_exception=False)
    client.force_login(personas["admin"].user)
    return client


@pytest.mark.parametrize(
    "rota",
    [
        pytest.param(
            r,
            id=r.nome,
            marks=[pytest.mark.known_bug(PAGINAS_QUEBRADAS_CONHECIDAS[r.nome])]
            if r.nome in PAGINAS_QUEBRADAS_CONHECIDAS
            else [],
        )
        for r in PAGINAS_SEM_PARAMETRO
    ],
)
def test_pagina_abre_sem_erro(rota, admin_client, builder):
    # Dados mínimos para as filas não ficarem vazias (renderiza linhas da tabela).
    for status in ESTEIRA_FELIZ:
        builder.em_status(status)
    resposta = admin_client.get(rota.url_exemplo())
    assert resposta.status_code < 500, f"GET {rota.url_exemplo()} -> HTTP {resposta.status_code}"


ROTAS_DETALHE_PROCESSO = [
    "pagamentos:process_detail",
    "pagamentos:processo_edit_detail",
    "pagamentos:processo_capa_detail",
    "pagamentos:processo_documentos_detail",
    "pagamentos:processo_pendencias_detail",
    "pagamentos:processo_fiscais_detail",
    "pagamentos:cancelar_processo_spoke_detail",
    "pagamentos:devolucao_create",
    "pagamentos:conferencia_processo_detail",
    "pagamentos:contabilizacao_processo_detail",
    "pagamentos:conselho_processo_detail",
    "pagamentos:arquivar_processo_detail",
]
STATUS_AMOSTRA = [
    ProcessoStatus.A_EMPENHAR,
    ProcessoStatus.A_PAGAR_PENDENTE_AUTORIZACAO,
    ProcessoStatus.PAGO_EM_CONFERENCIA,
    ProcessoStatus.ARQUIVADO,
]


def _casos_detalhe():
    for nome in ROTAS_DETALHE_PROCESSO:
        for status in STATUS_AMOSTRA:
            bug = DETALHES_QUEBRADOS_CONHECIDOS.get((nome, status)) or DETALHES_QUEBRADOS_CONHECIDOS.get((nome, "*"))
            yield pytest.param(
                nome, status, id=f"{nome.split(':')[1]}[{status}]",
                marks=[pytest.mark.known_bug(bug)] if bug else [],
            )


@pytest.mark.parametrize("nome_rota,status", list(_casos_detalhe()))
def test_tela_de_processo_abre_sem_erro(nome_rota, status, admin_client, builder):
    processo = builder.em_status(status)
    kwarg = "processo_id" if nome_rota == "pagamentos:devolucao_create" else "pk"
    resposta = admin_client.get(reverse(nome_rota, kwargs={kwarg: processo.pk}))
    assert resposta.status_code < 500, f"{nome_rota} [{status}] -> HTTP {resposta.status_code}"
