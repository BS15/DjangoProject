"""Ponte entre a interface e as definições de workflow (fase ponte do plano de reestruturação).

Enquanto os modelos ainda gravam o status como rótulo (FK de status), a interface consulta a
definição pelo rótulo: quais estados cada painel mostra, que cor tem cada estado, quais painéis
o usuário opera. Quando o modelo passar a usar o motor (Fase 2), só esta camada muda.

Falha de carga não derruba a tela: o system check ``workflow.E001`` já impede a aplicação de subir
com definição inválida; aqui, sem definição, as funções devolvem vazio e a interface usa os
fallbacks (cores por palavra-chave em ``commons/ui/status.py``).
"""

from __future__ import annotations

from dataclasses import dataclass

from commons.workflow.carregador import repositorio
from commons.workflow.definicao import Definicao, Painel
from commons.workflow.excecoes import DefinicaoInvalida, WorkflowNaoEncontrado

PROCESSO_PAGAMENTO = "processo_pagamento"


def definicao(workflow: str) -> Definicao | None:
    try:
        return repositorio().obter(workflow)
    except (WorkflowNaoEncontrado, DefinicaoInvalida):
        return None


def rotulos_do_painel(workflow: str, painel: str) -> tuple[str, ...]:
    """Rótulos (valores gravados no status) dos estados que o painel mostra, na ordem declarada.

    Levanta ``LookupError`` se o painel não existir: uma tela cujo painel foi removido da definição
    não deve listar nada por engano.
    """
    defn = definicao(workflow)
    if defn is None or painel not in defn.paineis:
        raise LookupError(f"Painel '{painel}' não está na definição '{workflow}'.")
    return tuple(defn.estados[codigo].rotulo for codigo in defn.paineis[painel].estados)


def cor_por_rotulo(rotulo: str) -> str | None:
    """Cor declarada para o estado com este rótulo, em qualquer workflow carregado."""
    alvo = (rotulo or "").strip().upper()
    if not alvo:
        return None
    try:
        repo = repositorio()
    except DefinicaoInvalida:
        return None
    for nome in repo.vigentes:
        estado = repo.obter(nome).estado_por_rotulo(alvo)
        if estado is not None and estado.cor:
            return estado.cor
    return None


def usuario_tem_papel(user, defn: Definicao, codigo_papel: str) -> bool:
    """Papel sem permissões nem grupos vale para qualquer usuário autenticado (a tela filtra)."""
    if not getattr(user, "is_authenticated", False):
        return False
    papel = defn.papeis.get(codigo_papel)
    if papel is None:
        return False
    if not papel.permissoes and not papel.grupos:
        return True
    if user.is_superuser:
        return True
    if any(user.has_perm(p) for p in papel.permissoes):
        return True
    return bool(papel.grupos) and user.groups.filter(name__in=papel.grupos).exists()


@dataclass(frozen=True)
class Etapa:
    """Painel visível ao usuário, pronto para a navegação."""

    painel: Painel
    total: int


def paineis_do_usuario(user, workflow: str, secao: str | None = None, *, contagens: dict | None = None) -> list[Etapa]:
    """Painéis de menu que o usuário opera, na ordem da definição, com o total de itens.

    ``contagens`` mapeia rótulo (maiúsculo) → quantidade; sem ele, total fica 0.
    """
    defn = definicao(workflow)
    if defn is None:
        return []
    contagens = contagens or {}
    etapas = []
    for painel in defn.paineis.values():
        if not painel.menu or (secao is not None and painel.secao != secao):
            continue
        if not usuario_tem_papel(user, defn, painel.papel):
            continue
        total = sum(contagens.get(defn.estados[c].rotulo.upper(), 0) for c in painel.estados)
        etapas.append(Etapa(painel, total))
    return etapas


def filtro_painel(workflow: str, painel: str, campo: str = "status__opcao_status"):
    """``Q`` que seleciona os objetos nos estados do painel (comparação sem diferenciar maiúsculas)."""
    from django.db.models import Q

    filtro = Q(pk__in=[])
    for rotulo in rotulos_do_painel(workflow, painel):
        filtro |= Q(**{f"{campo}__iexact": rotulo})
    return filtro


# Onde cada modelo grava o rótulo do status enquanto não usa o motor (Fase 2 troca por ``estado``).
CAMPO_STATUS = {"pagamentos.Processo": "status__opcao_status"}


def contagens_por_rotulo(workflow: str) -> dict[str, int]:
    """Quantidade de objetos por rótulo de estado, para os estados dos painéis de menu (1 consulta)."""
    from django.apps import apps
    from django.db.models import Count, Q

    defn = definicao(workflow)
    campo = CAMPO_STATUS.get(defn.modelo) if defn else None
    if not campo:
        return {}
    rotulos = {defn.estados[c].rotulo for p in defn.paineis.values() if p.menu for c in p.estados}
    filtro = Q(pk__in=[])
    for rotulo in rotulos:
        filtro |= Q(**{f"{campo}__iexact": rotulo})
    modelo = apps.get_model(defn.modelo)
    linhas = modelo.objects.filter(filtro).values(campo).annotate(n=Count("pk"))
    return {(linha[campo] or "").upper(): linha["n"] for linha in linhas}
