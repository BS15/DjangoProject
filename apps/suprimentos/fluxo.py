"""Consultas do suprimento de fundos às definições de workflow.

Duas definições governam o módulo (``workflows/``):

* ``suprimento_fundos`` — o suprimento (``SuprimentoDeFundos``): aberto → encerrado / cancelado;
* ``prestacao_suprimento`` — a prestação de contas (``PrestacaoContasSuprimento``):
  aberta → enviada → encerrada, com devolução para correção.

O código de ``apps/suprimentos`` pergunta à definição em vez de fixar códigos de estado: chama as
transições pela ``acao``, agrupa estados por ``etiquetas`` e acha a fila de revisão pelo painel cuja
``url`` é a tela. Renomear um estado ou acrescentar uma etapa no YAML não quebra as telas.
"""

from __future__ import annotations

from commons.workflow.carregador import repositorio
from commons.workflow.excecoes import (
    DefinicaoInvalida,
    TransicaoBloqueada,
    WorkflowNaoEncontrado,
)

SUPRIMENTO_FUNDOS = "suprimento_fundos"
PRESTACAO_SUPRIMENTO = "prestacao_suprimento"

# Etiquetas de estado que o código consulta (documentadas nos YAML).
ACEITA_DESPESAS = "aceita_despesas"          # suprimento em aplicação / prestação aberta ao suprido
LIBERA_CONFERENCIA = "libera_conferencia"    # suprimento não segura mais a conferência do processo

# Ações e telas usadas pelas telas especializadas (system check avisa se faltarem na definição).
ACOES_SUPRIMENTO = {"cancelar", "encerrar"}
ACOES_PRESTACAO = {"enviar", "devolver_para_correcao", "aprovar"}
ROTA_REVISAO_PRESTACOES = "suprimentos:revisar_prestacoes_list"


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
