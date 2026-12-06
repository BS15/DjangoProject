"""Infraestrutura dos testes do motor: modelos de teste, catálogo de teste e definição padrão."""

import copy

import pytest
from django.contrib.auth.models import Group, Permission, User
from django.db import connection

from commons.workflow import carregador
from commons.workflow.carregador import Repositorio
from commons.workflow.definicao import construir
from commons.workflow.registro import (
    CATALOGO,
    efeito,
    guarda_obrigatoria,
    registrar_marcos,
)

from .modelos import ItemTeste, PedidoTeste


@pytest.fixture(scope="session")
def django_db_setup(django_db_setup, django_db_blocker):
    """Cria as tabelas dos modelos de teste uma vez por sessão (não fazem parte das migrações)."""
    with django_db_blocker.unblock():
        with connection.schema_editor() as editor:
            editor.create_model(PedidoTeste)
            editor.create_model(ItemTeste)
        # Content types gravados fora das transações de teste: o cache do ContentTypeManager
        # sobrevive ao rollback e apontaria para linhas inexistentes.
        from django.contrib.contenttypes.models import ContentType
        ContentType.objects.get_for_model(PedidoTeste)
        ContentType.objects.get_for_model(ItemTeste)
    yield


# --------------------------------------------------------------------------- catálogo de teste
EFEITOS_EXECUTADOS = []


@efeito("registrar_chamada_teste")
def registrar_chamada_teste(obj, *, contexto, rotulo: str = ""):
    EFEITOS_EXECUTADOS.append((obj.pk, contexto.transicao.codigo, contexto.origem, contexto.destino.codigo, rotulo))


@efeito("falhar_teste")
def falhar_teste(obj, *, contexto):
    raise RuntimeError("efeito falhou")


@guarda_obrigatoria("pedido_teste")
def _obrigatoria_valor_ao_aprovar(obj, transicao, destino):
    """Simula uma guarda legal: chegar a estado com marco 'aprovado' exige valor positivo."""
    if destino.marco == "aprovado" and obj.valor <= 0:
        return ["[obrigatória] valor deve ser positivo para aprovar."]
    return []


registrar_marcos("pedido_teste", obrigatorios={"conferido"}, precedencia={"aprovado": ["conferido"]})


# --------------------------------------------------------------------------- definição padrão
DEFINICAO_BASE = {
    "workflow": "pedido_teste",
    "versao": 1,
    "modelo": "workflow_testes.PedidoTeste",
    "papeis": {
        "solicitante": {"descricao": "Quem cria", "grupos": ["SOLICITANTES"]},
        "conferente": {"grupos": ["CONFERENTES"]},
        "aprovador": {"grupos": ["APROVADORES"], "permissoes": ["auth.change_group"], "cargo_assinatura": "Presidente"},
    },
    "estados": {
        "rascunho": {"rotulo": "Rascunho", "inicial": True},
        "em_conferencia": {"rotulo": "Em Conferência", "fila": {"titulo": "Conferência"}},
        "conferido": {"rotulo": "Conferido", "marco": "conferido", "bloqueio": "somente_documentos"},
        "aprovado": {"rotulo": "Aprovado", "marco": "aprovado", "selado": True, "bloqueio": "total"},
        "cancelado": {"rotulo": "Cancelado", "final": True, "bloqueio": "total"},
        "arquivado": {"rotulo": "Arquivado", "final": True, "bloqueio": "total"},
    },
    "transicoes": {
        "enviar": {"de": "rascunho", "para": "em_conferencia", "papel": "solicitante", "em_lote": True,
                   "guardas": [{"campo_preenchido": {"campo": "descricao"}}]},
        "conferir": {"de": "em_conferencia", "para": "conferido", "papel": "conferente",
                     "guardas": [{"exige_relacao": {"relacao": "itens", "minimo": 1}},
                                 {"todos_verdadeiros": {"relacao": "itens", "campo": "conferido"}}],
                     "efeitos": [{"registrar_chamada_teste": {"rotulo": "conferido"}}]},
        "devolver": {"de": "em_conferencia", "para": "rascunho", "papel": "conferente", "exige_justificativa": True},
        "aprovar": {"de": "conferido", "para": "aprovado", "papel": "aprovador",
                    "formulario": [{"campo": "parecer", "tipo": "texto_longo", "obrigatorio": True},
                                   {"campo": "valor_aprovado", "tipo": "valor"},
                                   {"campo": "modalidade", "tipo": "escolha", "opcoes": ["normal", "urgente"]}]},
        "aprovar_urgente": {"de": "em_conferencia", "para": "conferido", "papel": "aprovador",
                            "quando": [{"campo_igual": {"campo": "urgente", "valor": True}}]},
        "arquivar": {"de": "aprovado", "para": "arquivado", "papel": "aprovador"},
        "cancelar": {"de": ["rascunho", "em_conferencia", "conferido"], "para": "cancelado", "papel": "solicitante"},
    },
}


def definicao_bruta(**alteracoes):
    dados = copy.deepcopy(DEFINICAO_BASE)
    dados.update(alteracoes)
    return dados


@pytest.fixture
def repo():
    """Instala a definição padrão como repositório do motor durante o teste."""
    r = Repositorio()
    r.adicionar(construir(definicao_bruta()))
    carregador.definir_repositorio(r)
    EFEITOS_EXECUTADOS.clear()
    yield r
    carregador.definir_repositorio(None)


@pytest.fixture
def usuarios(db):
    def criar(nome, grupos=(), perms=(), superuser=False):
        u = User.objects.create_user(nome, password="x", is_superuser=superuser)
        for g in grupos:
            u.groups.add(Group.objects.get_or_create(name=g)[0])
        for p in perms:
            app, codename = p.split(".")
            u.user_permissions.add(Permission.objects.get(content_type__app_label=app, codename=codename))
        return User.objects.get(pk=u.pk)  # recarrega para limpar cache de permissões

    return {
        "solicitante": criar("sol", ["SOLICITANTES"]),
        "conferente": criar("conf", ["CONFERENTES"]),
        "aprovador": criar("apr", ["APROVADORES"]),
        "aprovador_por_perm": criar("apr_perm", perms=["auth.change_group"]),
        "admin": criar("adm", superuser=True),
        "ninguem": criar("ninguem"),
    }


@pytest.fixture
def novo_pedido(repo):
    from commons.workflow.api import get_workflow

    def criar(**campos):
        pedido = PedidoTeste(**campos)
        get_workflow(PedidoTeste).iniciar(pedido)
        return pedido
    return criar


__all__ = ["CATALOGO", "EFEITOS_EXECUTADOS", "definicao_bruta"]
