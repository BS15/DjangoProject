"""Integridade estrutural: URLs referenciadas existem e regras de arquitetura são cumpridas.

Regras verificadas (fonte: .github/copilot-instructions.md, docs/arquitetura/manager_worker.md,
docs/governanca/matriz_permissoes.md):

1. Todo ``{% url %}`` em template e todo ``redirect()/reverse()`` no código aponta para
   uma rota existente — caso contrário a tela/ação quebra com NoReverseMatch (HTTP 500).
2. Toda view roteada é protegida por ``@permission_required`` (RBAC global).
3. Actions (``*_action``) aceitam apenas POST.
4. Nenhum link (``<a href>``) aponta para uma action: o clique faria GET e cairia em 405.
"""

import pytest
from django.test import Client

from tests.integridade.rotas import (
    links_de_template,
    nomes_rotas,
    permissoes_declaradas,
    referencias_de_url,
    todas_rotas,
)

pytestmark = pytest.mark.integridade

ROTAS = todas_rotas()
NOMES = nomes_rotas()
REFERENCIAS = referencias_de_url()
LINKS = links_de_template()

# Rotas que, por desenho, não exigem permissão específica (apenas login global).
SEM_PERMISSAO_POR_DESENHO = {
    "pagamentos:home_detail",  # home: painel de entrada após login
    # Acesso contextual (controle_acesso_contextual.md): a view filtra/decide por objeto.
    "pagamentos:liquidacoes_list",  # fiscal de contrato vê apenas as próprias notas
    "pagamentos:alternar_ateste_nota_action",  # fiscal designado na liquidação ou backoffice
    "pagamentos:arquivo_seguro_detail",  # _has_access() por documento
}

# Referências quebradas já catalogadas (ver tests/known_bugs.py).
REFERENCIAS_QUEBRADAS_CONHECIDAS = {
    "adicionar_despesa_view": "BUG-003",
    "analise_reuniao": "BUG-001",
    "api_fatiar_comprovantes": "BUG-001",
    "api_vincular_comprovantes": "BUG-001",
    "conferencia_processo": "BUG-001",
    "conselho_processo": "BUG-001",
    "contabilizacao_processo": "BUG-001",
    "contas_a_pagar": "BUG-001",
    "criar_reuniao_action": "BUG-001",
    "gerar_parecer_conselho": "BUG-001",
    "gerar_relatorio_prestacao_contas": "BUG-003",
    "gerar_termo_prestacao_contas": "BUG-003",
    "lancamento_bancario": "BUG-001",
    "painel_autorizacao": "BUG-001",
    "painel_comprovantes": "BUG-001",
    "painel_conferencia": "BUG-001",
    "painel_conselho": "BUG-001",
    "painel_contabilizacao": "BUG-001",
    "painel_pendencias_action": "BUG-001",
    "painel_revisar_prestacoes": "BUG-003",
    "revisar_prestacao_suprimento": "BUG-003",
    "revisar_prestacoes_suprimento": "BUG-003",
    "desenvolvedor:gerar_dados_fake": "BUG-022",
    "desenvolvedor:painel_permissoes_dev": "BUG-022",
    "desenvolvedor:painel_teste_pdfs": "BUG-022",
    "documentos_fiscais": "BUG-022",
    "gerar_pdf_fake": "BUG-022",
}
ROTAS_SEM_RBAC_CONHECIDAS = {
    "verbas_indenizatorias:api_add_documento_verba": "BUG-023",
    "verbas_indenizatorias:tabela_valores_unitarios_list": "BUG-023",
}
ACTIONS_ACEITAM_GET_CONHECIDAS = {}  # nome -> BUG-ID
LINKS_PARA_ACTION_CONHECIDOS = {  # nome da action -> BUG-ID
    "pagamentos:registrar_devolucao_action": "BUG-058",
    "suprimentos:cancelar_suprimento_action": "BUG-058",
    "verbas_indenizatorias:add_auxilio_action": "BUG-058",
    "verbas_indenizatorias:add_jeton_action": "BUG-058",
    "verbas_indenizatorias:add_reembolso_action": "BUG-058",
    "verbas_indenizatorias:add_tabela_valor_unitario_action": "BUG-058",
    "verbas_indenizatorias:edit_tabela_valor_unitario_action": "BUG-058",
}


def _param(nome, conhecidos):
    marks = [pytest.mark.known_bug(conhecidos[nome])] if nome in conhecidos else []
    return pytest.param(nome, marks=marks, id=nome)


@pytest.mark.parametrize(
    "nome_url",
    [_param(n, REFERENCIAS_QUEBRADAS_CONHECIDAS) for n in sorted(REFERENCIAS)],
)
def test_nome_de_url_referenciado_existe(nome_url):
    if nome_url in {"login", "logout", "password_change"} or nome_url.startswith("admin:"):
        pytest.skip("rota de autenticação/admin do Django")
    if nome_url.startswith("desenvolvedor:") and not any(n.startswith("desenvolvedor:") for n in NOMES):
        pytest.skip("ferramentas de desenvolvedor só são montadas com DEBUG=True (DjangoProject/urls.py)")
    assert nome_url in NOMES, (
        f"URL '{nome_url}' é referenciada em {sorted(REFERENCIAS[nome_url])} mas não existe no roteamento "
        "(NoReverseMatch em tempo de execução)."
    )


@pytest.mark.parametrize(
    "rota",
    [
        pytest.param(
            r,
            id=r.nome,
            marks=[pytest.mark.known_bug(ROTAS_SEM_RBAC_CONHECIDAS[r.nome])] if r.nome in ROTAS_SEM_RBAC_CONHECIDAS else [],
        )
        for r in ROTAS
        if r.nome not in SEM_PERMISSAO_POR_DESENHO
    ],
)
def test_view_declara_permission_required(rota):
    perms = permissoes_declaradas(rota.callback)
    assert perms, f"{rota.nome} ({rota.padrao}) não declara @permission_required."


@pytest.mark.django_db
@pytest.mark.parametrize(
    "rota",
    [
        pytest.param(
            r,
            id=r.nome,
            marks=[pytest.mark.known_bug(ACTIONS_ACEITAM_GET_CONHECIDAS[r.nome])]
            if r.nome in ACTIONS_ACEITAM_GET_CONHECIDAS
            else [],
        )
        for r in ROTAS
        if r.eh_action
    ],
)
def test_action_rejeita_get(rota, django_user_model):
    """Actions mutam estado: GET deve ser 405 (nunca executar a ação nem renderizar)."""
    admin = django_user_model.objects.create_superuser("root_get", "r@ex.com", "x")
    client = Client(raise_request_exception=False)
    client.force_login(admin)
    resposta = client.get(rota.url_exemplo())
    assert resposta.status_code == 405, f"GET {rota.url_exemplo()} retornou {resposta.status_code}"


ACTIONS = {r.nome for r in ROTAS if r.eh_action}


@pytest.mark.parametrize(
    "nome_url",
    [_param(n, LINKS_PARA_ACTION_CONHECIDOS) for n in sorted(LINKS) if n in ACTIONS],
)
def test_link_nao_aponta_para_action(nome_url):
    """Um ``<a href>`` navega por GET; actions só aceitam POST (regra 3) e responderiam 405."""
    pytest.fail(
        f"<a href> para a action '{nome_url}' em {sorted(LINKS[nome_url])}: o clique responde 405. "
        "Aponte para a tela GET correspondente (spoke/form) ou use um <form method=post>."
    )


def test_varredura_de_links_encontra_links():
    """Sanidade do regex da regra 4: a varredura enxerga os links dos templates."""
    assert "pagamentos:processo_create" in LINKS
