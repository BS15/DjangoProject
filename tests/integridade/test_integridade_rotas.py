"""Integridade estrutural: URLs referenciadas existem e regras de arquitetura são cumpridas.

Regras verificadas (fonte: .github/copilot-instructions.md, docs/arquitetura/manager_worker.md,
docs/governanca/matriz_permissoes.md):

1. Todo ``{% url %}`` em template e todo ``redirect()/reverse()`` no código aponta para
   uma rota existente — caso contrário a tela/ação quebra com NoReverseMatch (HTTP 500).
2. Toda view roteada é protegida por ``@permission_required`` (RBAC global).
3. Actions (``*_action``) aceitam apenas POST.
4. Toda permissão citada no código ou em templates existe (``app_label.codename``).
"""

import pytest
from django.apps import apps as django_apps
from django.test import Client

from tests.integridade.rotas import (
    nomes_rotas,
    permissoes_declaradas,
    referencias_de_permissao,
    referencias_de_url,
    todas_rotas,
)

pytestmark = pytest.mark.integridade

ROTAS = todas_rotas()
NOMES = nomes_rotas()
REFERENCIAS = referencias_de_url()

# Rotas que, por desenho, não exigem permissão específica (apenas login global).
SEM_PERMISSAO_POR_DESENHO = {
    "pagamentos:home_detail",  # home: painel de entrada após login
    # Acesso contextual (controle_acesso_contextual.md): a view filtra/decide por objeto.
    "pagamentos:liquidacoes_list",  # fiscal de contrato vê apenas as próprias notas
    "pagamentos:alternar_ateste_nota_action",  # fiscal designado na liquidação ou backoffice
    "pagamentos:arquivo_seguro_detail",  # _has_access() por documento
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
    # Suprido: acesso pelo vínculo credor.usuario, sem permissão (controle_acesso_contextual.md §3.1).
    "suprimentos:suprimentos_list",  # backoffice vê todos; o suprido, os seus; os demais, 403
    "suprimentos:suprimento_detail",  # suprido ou backoffice de suprimentos
    "suprimentos:adicionar_despesa_create",
    "suprimentos:adicionar_despesa_action",
    "suprimentos:enviar_prestacao_suprimento_action",
    "suprimentos:relatorio_prestacao_contas_pdf",  # suprido ou revisor
    # Diagnóstico de integrações (só com DEBUG=True): restrito a superusuário, não a permissão.
    "desenvolvedor:api_saude_conexoes",
    "desenvolvedor:api_saude_autentique",
}

# Referências quebradas já catalogadas (ver tests/known_bugs.py).
REFERENCIAS_QUEBRADAS_CONHECIDAS: dict[str, str] = {}  # nome -> BUG-ID
ROTAS_SEM_RBAC_CONHECIDAS: dict[str, str] = {}  # nome -> BUG-ID
ACTIONS_ACEITAM_GET_CONHECIDAS = {}  # nome -> BUG-ID
# Permissões citadas que não existem: só superusuário passa (has_perm é sempre False).
PERMISSOES_INEXISTENTES_CONHECIDAS: dict[str, str] = {}  # permissão -> BUG-ID

# Actions POST que nenhum template alcança (plano_correcao_retencoes.md, Etapa 7 — prevenção).
ACTIONS_SEM_FORMULARIO_CONHECIDAS: dict[str, str] = {}  # nome -> BUG-ID
# Exceções justificadas: não são acionadas por formulário de template.
ACTIONS_SEM_FORMULARIO_POR_DESENHO = {
    "desenvolvedor:gerar_dummy_pdf_action",  # ferramenta de desenvolvedor (DEBUG)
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


def _alcancada_pela_interface(nome, referencias):
    """Referenciada por template/JS, ou por um nome de rota guardado em Python para o template (form_action_url)."""
    arquivos = referencias.get(nome, set())
    return any(a.endswith((".html", ".js")) for a in arquivos) or any(
        a.endswith(".py") and "/views/" in a for a in arquivos
    )


@pytest.mark.parametrize(
    "nome_action",
    [
        _param(r.nome, ACTIONS_SEM_FORMULARIO_CONHECIDAS)
        for r in ROTAS
        if r.eh_action and r.nome not in ACTIONS_SEM_FORMULARIO_POR_DESENHO
    ],
)
def test_action_post_tem_formulario_na_interface(nome_action):
    """Toda action POST precisa de um formulário/botão em algum template (evita actions órfãs, ex.: BUG-043)."""
    assert _alcancada_pela_interface(nome_action, REFERENCIAS), (
        f"{nome_action} não é referenciada por nenhum template: a ação não tem como ser acionada pela interface."
    )


def _permissoes_existentes() -> set[str]:
    existentes = set()
    for modelo in django_apps.get_models():
        meta = modelo._meta
        existentes |= {f"{meta.app_label}.{codename}" for codename, _ in meta.permissions}
        existentes |= {f"{meta.app_label}.{acao}_{meta.model_name}" for acao in meta.default_permissions}
    return existentes


_PERMISSOES_CITADAS = referencias_de_permissao(
    {cfg.label for cfg in django_apps.get_app_configs()},
    ignorar={cfg.name for cfg in django_apps.get_app_configs()},
)


@pytest.mark.parametrize(
    "permissao",
    [_param(p, PERMISSOES_INEXISTENTES_CONHECIDAS) for p in sorted(_PERMISSOES_CITADAS)],
)
def test_permissao_citada_existe(permissao):
    """Permissão com rótulo de app errado (ex.: ``pagamentos.pode_gerenciar_jetons``) bloqueia a tela para todos."""
    assert permissao in _permissoes_existentes(), (
        f"{permissao} não existe; citada em {sorted(_PERMISSOES_CITADAS[permissao])}"
    )
