"""Consultas genéricas a uma definição de workflow, por nome do workflow.

Telas e serviços perguntam à definição em vez de fixar códigos de estado: chamam transições pela
``acao``, agrupam estados por ``etiquetas`` e listam os estados para filtros. Funções sem estado de
módulo: cada app passa o nome do seu workflow.
"""

from __future__ import annotations

from commons.workflow.carregador import repositorio
from commons.workflow.excecoes import (
    DefinicaoInvalida,
    TransicaoBloqueada,
    WorkflowNaoEncontrado,
)


def _definicoes(workflow: str):
    try:
        return repositorio().versoes(workflow)
    except (DefinicaoInvalida, WorkflowNaoEncontrado):
        return []


def vigente(workflow: str):
    return repositorio().obter(workflow)


def tem_etiqueta(obj, etiqueta: str) -> bool:
    """O estado atual do objeto (na versão gravada nele) tem a etiqueta."""
    if obj is None or not obj.estado:
        return False
    try:
        return etiqueta in obj.estado_def.etiquetas
    except (TransicaoBloqueada, WorkflowNaoEncontrado):
        return False


def estado_final(obj) -> bool:
    try:
        return bool(obj.estado) and obj.estado_def.final
    except (TransicaoBloqueada, WorkflowNaoEncontrado):
        return False


def estados_com_etiqueta(workflow: str, etiqueta: str) -> tuple[str, ...]:
    """Estados (de todas as versões carregadas) marcados com a etiqueta."""
    vistos: dict[str, None] = {}
    for defn in _definicoes(workflow):
        vistos.update(dict.fromkeys(defn.estados_com_etiqueta(etiqueta)))
    return tuple(vistos)


def escolhas_de_estado(workflow: str) -> list[tuple[str, str]]:
    """``choices`` de estado para filtros: vigente primeiro, depois estados só de versões antigas."""
    try:
        atual = vigente(workflow)
    except (DefinicaoInvalida, WorkflowNaoEncontrado):
        return []
    vistos: dict[str, str] = {}
    for defn in sorted(_definicoes(workflow), key=lambda d: d is not atual):
        for codigo, estado in defn.estados.items():
            vistos.setdefault(codigo, estado.rotulo)
    return list(vistos.items())


def acao_disponivel(obj, acao: str) -> bool:
    """A ação parte do estado atual do objeto (na versão dele)."""
    if obj is None or not obj.estado:
        return False
    try:
        return obj.workflow.definicao.transicao_por_acao(acao, obj.estado) is not None
    except WorkflowNaoEncontrado:
        return False


def usuario_pode(usuario, obj, acao: str) -> bool:
    """A ação parte do estado do objeto e o usuário tem o papel dela (mesma regra do motor)."""
    if not acao_disponivel(obj, acao):
        return False
    wf = obj.workflow
    transicao = wf.definicao.transicao_por_acao(acao, obj.estado)
    return wf.usuario_tem_papel(usuario, transicao.papel)


def usuario_tem_papel_da_acao(usuario, workflow: str, acao: str) -> bool:
    """O usuário tem o papel de alguma transição com a ação, em alguma versão carregada."""
    from commons.workflow.engine import Workflow

    for defn in _definicoes(workflow):
        wf = Workflow(defn)
        if any(not t.automatica and wf.usuario_tem_papel(usuario, t.papel) for t in defn.transicoes_por_acao(acao)):
            return True
    return False


def estado_inicial(workflow: str) -> str:
    return vigente(workflow).estado_inicial.codigo
