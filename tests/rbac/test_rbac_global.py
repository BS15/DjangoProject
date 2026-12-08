"""RBAC global (docs/governanca/matriz_permissoes.md, docs/arquitetura/domain_knowledge.md §4).

* Anônimo: toda rota redireciona ao login (GlobalLoginRequiredMiddleware).
* Usuário autenticado SEM permissões: toda rota responde 403 — nenhuma tela ou
  ação deve ficar acessível só por estar logado.
"""

import pytest
from django.contrib.auth import get_user_model
from django.test import Client

from tests.integridade.rotas import todas_rotas

pytestmark = [pytest.mark.excecao, pytest.mark.django_db]

ROTAS = todas_rotas()
LIVRES_PARA_LOGADO = {
    "pagamentos:home_detail",
    # Acesso contextual por desenho (controle_acesso_contextual.md): resposta filtrada/negada por objeto.
    "pagamentos:liquidacoes_list",
    "pagamentos:alternar_ateste_nota_action",  # fiscal da liquidação ou backoffice (testado em test_pagamentos_fluxo_feliz)
    "pagamentos:arquivo_seguro_detail",
    # Prestação de contas de diária: beneficiário pelo vínculo com o credor (controle_acesso_contextual.md §1.1).
    "verbas_indenizatorias:minha_prestacao_list",
    "verbas_indenizatorias:prestacao_diaria_detail",
    "verbas_indenizatorias:registrar_comprovante_action",
    "verbas_indenizatorias:encerrar_prestacao_action",
    "verbas_indenizatorias:termo_prestacao_contas_pdf",
    "verbas_indenizatorias:relatorio_viagem_pdf",  # modelo do relatório: mesmo acesso do termo
    # Solicitação de diária: qualquer funcionário; acesso só às próprias diárias (controle_acesso_contextual.md).
    "verbas_indenizatorias:minhas_diarias_list",
    "verbas_indenizatorias:diaria_create",
    "verbas_indenizatorias:add_diaria_action",
    "verbas_indenizatorias:diaria_detail",
    "verbas_indenizatorias:solicitar_reembolso_diaria_spoke",  # reembolso pedido junto com a diária
    "verbas_indenizatorias:solicitar_reembolso_diaria_action",
    "verbas_indenizatorias:trechos_reembolso_spoke",  # quem vê a diária vê os trechos do reembolso
    "verbas_indenizatorias:salvar_trechos_reembolso_action",
    "verbas_indenizatorias:solicitar_autorizacao_diaria_action",
    "verbas_indenizatorias:diaria_documentos_detail",  # documentos da solicitação: quem vê a diária
    "verbas_indenizatorias:diaria_documentos_action",  # dono em rascunho ou backoffice
    "verbas_indenizatorias:api_valor_unitario_diaria",
    "verbas_indenizatorias:api_diarias_iniciais_por_beneficiario",
    # Suprido: vínculo credor.usuario (testado em tests/fluxos/test_suprimentos.py::TestQuemNaoPodeAgir).
    "suprimentos:suprimentos_list",
    "suprimentos:suprimento_detail",
    "suprimentos:adicionar_despesa_create",
    "suprimentos:adicionar_despesa_action",
    "suprimentos:enviar_prestacao_suprimento_action",
    "suprimentos:relatorio_prestacao_contas_pdf",
}

# nome da rota -> BUG-ID (preenchido na triagem)
ROTAS_ACESSIVEIS_SEM_PERMISSAO_CONHECIDAS = {}


@pytest.mark.parametrize("rota", ROTAS, ids=[r.nome for r in ROTAS])
def test_anonimo_e_redirecionado_ao_login(rota):
    resposta = Client(raise_request_exception=False).get(rota.url_exemplo())
    assert resposta.status_code == 302
    assert "/accounts/login/" in resposta["Location"]


@pytest.fixture
def cliente_sem_permissao():
    user = get_user_model().objects.create_user("sem_perm_rbac", "s@ex.com", "x")
    client = Client(raise_request_exception=False)
    client.force_login(user)
    return client


@pytest.mark.parametrize(
    "rota",
    [
        pytest.param(
            r,
            id=r.nome,
            marks=[pytest.mark.known_bug(ROTAS_ACESSIVEIS_SEM_PERMISSAO_CONHECIDAS[r.nome])]
            if r.nome in ROTAS_ACESSIVEIS_SEM_PERMISSAO_CONHECIDAS
            else [],
        )
        for r in ROTAS
        if r.nome not in LIVRES_PARA_LOGADO
    ],
)
def test_usuario_sem_permissao_recebe_403(rota, cliente_sem_permissao):
    url = rota.url_exemplo()
    resposta = cliente_sem_permissao.get(url)
    if resposta.status_code == 405:
        resposta = cliente_sem_permissao.post(url)
    assert resposta.status_code == 403, f"{url} -> HTTP {resposta.status_code} para usuário sem permissão"
