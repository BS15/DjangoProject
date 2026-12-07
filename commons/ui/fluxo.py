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
    """Mesma regra do motor (``Workflow.usuario_tem_papel``): interface e motor nunca divergem.

    Papel aberto a qualquer usuário autenticado precisa de ``qualquer_usuario: true``.
    """
    from commons.workflow.engine import Workflow

    return Workflow(defn).usuario_tem_papel(user, codigo_papel)


def usuario_tem_algum_papel(user, workflow: str, *, incluir_abertos: bool = False) -> bool:
    """Usuário com o papel de algum PAINEL do workflow (superusuário: sim).

    Só papéis de painel contam (quem tem uma etapa de trabalho); papéis ``qualquer_usuario`` só
    com ``incluir_abertos`` (senão todo usuário autenticado passaria).
    """
    defn = definicao(workflow)
    if defn is None or not getattr(user, "is_authenticated", False):
        return False
    if user.is_superuser:
        return True
    papeis = {p.papel for p in defn.paineis.values()}
    return any(
        usuario_tem_papel(user, defn, codigo)
        for codigo in papeis
        if codigo in defn.papeis and (incluir_abertos or not defn.papeis[codigo].qualquer_usuario)
    )


# Seções que a barra lateral desenha com título próprio; painéis de outra seção (ou sem seção)
# entram em ``OUTRAS``, desenhada no fim, para que nenhum painel do YAML fique sem link.
SECOES_MENU = ("pre_pagamento", "pagamento", "controle")
OUTRAS = "__outras__"


def _na_secao(painel: Painel, secao: str) -> bool:
    if secao == OUTRAS:
        return painel.secao not in SECOES_MENU
    return painel.secao == secao


# workflow -> nome de rota da tela genérica de painel (recebe ``codigo=<painel>``). Painéis sem
# ``url`` no YAML abrem nela. Registrado pelo app dono do modelo.
TELAS_GENERICAS: dict[str, str] = {}


def registrar_tela_generica(workflow: str, rota: str) -> None:
    TELAS_GENERICAS[workflow] = rota


def href_do_painel(workflow: str, painel: Painel) -> str:
    from django.urls import reverse

    if painel.url:
        return reverse(painel.url)
    rota = TELAS_GENERICAS.get(workflow)
    return reverse(rota, kwargs={"codigo": painel.codigo}) if rota else ""


@dataclass(frozen=True)
class Etapa:
    """Painel visível ao usuário, pronto para a navegação."""

    painel: Painel
    total: int
    href: str = ""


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
        if not painel.menu or (secao is not None and not _na_secao(painel, secao)):
            continue
        if not usuario_tem_papel(user, defn, painel.papel):
            continue
        total = sum(contagens.get(defn.estados[c].rotulo.upper(), 0) for c in painel.estados)
        href = href_do_painel(workflow, painel)
        if href:
            etapas.append(Etapa(painel, total, href))
    return etapas


class PainelNaoConfigurado(LookupError):
    """A definição vigente (nem versão anterior) não tem painel para a tela/código pedido."""


def estados_do_painel(workflow: str, painel: str) -> tuple[str, ...]:
    """Códigos dos estados de um painel; ``LookupError`` se o workflow ou o painel não existir."""
    defn = definicao(workflow)
    if defn is None or painel not in defn.paineis:
        raise PainelNaoConfigurado(f"Painel '{painel}' não existe no workflow '{workflow}'.")
    return defn.paineis[painel].estados


def _versoes(workflow: str) -> list[tuple[Definicao, list[str]]]:
    """Cada definição carregada do workflow com as versões gravadas que resolvem para ela."""
    try:
        repo = repositorio()
    except DefinicaoInvalida:
        return []
    por_defn: dict[int, tuple[Definicao, list[str]]] = {}
    for versao, defn in repo.definicoes.get(workflow, {}).items():
        por_defn.setdefault(id(defn), (defn, []))[1].append(versao)
    vigente = repo.obter(workflow) if workflow in repo.vigentes else None
    if vigente is not None and id(vigente) in por_defn:
        por_defn[id(vigente)][1].append("")  # registro sem versão gravada segue a vigente
    return list(por_defn.values())


def _filtro_por_versao(workflow: str, escolher, prefixo: str):
    """``Q`` que, para cada versão, casa ``estado`` com os estados escolhidos naquela versão.

    Um registro gravado na v1 continua aparecendo no painel da v1 mesmo que a v2 tenha removido o
    estado. ``escolher(defn)`` devolve os estados (vazio = a versão não tem o painel).
    """
    from django.db.models import Q

    filtro, achou = Q(pk__in=[]), False
    for defn, versoes in _versoes(workflow):
        estados = tuple(escolher(defn))
        if not estados:
            continue
        achou = True
        filtro |= Q(**{f"{prefixo}estado__in": estados, f"{prefixo}workflow_versao__in": versoes})
    if not achou:
        raise PainelNaoConfigurado(f"Nenhuma versão de '{workflow}' tem o painel pedido.")
    return filtro


def filtro_painel(workflow: str, painel: str, campo: str = "estado"):
    """``Q`` que seleciona os objetos nos estados do painel ``painel`` (código), em todas as versões."""
    prefixo = campo[: -len("estado")] if campo.endswith("estado") else ""
    return _filtro_por_versao(
        workflow, lambda d: d.paineis[painel].estados if painel in d.paineis else (), prefixo,
    )


def paineis_da_rota(workflow: str, rota: str) -> list[Painel]:
    """Painéis da definição vigente ligados à tela ``rota`` (nome de rota em ``url:``)."""
    defn = definicao(workflow)
    return defn.paineis_da_rota(rota) if defn is not None else []


def filtro_da_rota(workflow: str, rota: str, prefixo: str = ""):
    """``Q`` dos objetos que a tela ``rota`` mostra: estados dos painéis cuja ``url`` é ela.

    É assim que uma tela especializada acha seus estados sem conhecer código de painel nem de
    estado. ``PainelNaoConfigurado`` se nenhuma versão liga um painel a essa tela.
    """
    return _filtro_por_versao(
        workflow, lambda d: tuple(dict.fromkeys(c for p in d.paineis_da_rota(rota) for c in p.estados)), prefixo,
    )


def tela_configurada(workflow: str, rota: str) -> bool:
    try:
        filtro_da_rota(workflow, rota)
    except PainelNaoConfigurado:
        return False
    return True


def contagens_por_rotulo(workflow: str) -> dict[str, int]:
    """Quantidade de objetos por rótulo (maiúsculas) dos estados dos painéis de menu (1 consulta)."""
    from django.apps import apps
    from django.db.models import Count

    defn = definicao(workflow)
    if defn is None or not defn.modelo:
        return {}
    codigos = {c for p in defn.paineis.values() if p.menu for c in p.estados}
    modelo = apps.get_model(defn.modelo)
    linhas = modelo.objects.filter(estado__in=codigos).values("estado").annotate(n=Count("pk"))
    return {defn.estados[linha["estado"]].rotulo.upper(): linha["n"] for linha in linhas}
