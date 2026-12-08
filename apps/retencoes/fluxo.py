"""Consultas das retenções de imposto à definição de workflow (``workflows/retencao_imposto.yaml``).

O código de ``apps/retencoes`` pergunta à definição em vez de fixar códigos de estado: chama as
transições pela ``acao`` e agrupa estados por ``etiquetas``. Renomear um estado ou acrescentar uma
etapa no YAML (por exemplo, uma conferência da guia antes de dar a retenção como recolhida) não
quebra as telas.
"""

from __future__ import annotations

from commons.workflow.carregador import repositorio
from commons.workflow.excecoes import DefinicaoInvalida, WorkflowNaoEncontrado

RETENCAO_IMPOSTO = "retencao_imposto"

# Etiquetas de estado que o código consulta (documentadas no YAML).
AGRUPAVEL = "agrupavel"    # sem processo de recolhimento: pode ser agrupada
RECOLHIDA = "recolhida"    # imposto recolhido: não segura a conferência do processo que reteve

# Ações chamadas pelos serviços (o system check avisa se faltarem na definição).
ACAO_AGRUPAR = "agrupar"
ACAO_REGISTRAR_RECOLHIMENTO = "registrar_recolhimento"
ACOES_RETENCAO = {ACAO_AGRUPAR, ACAO_REGISTRAR_RECOLHIMENTO}


def _definicoes():
    try:
        return repositorio().versoes(RETENCAO_IMPOSTO)
    except (DefinicaoInvalida, WorkflowNaoEncontrado):
        return []


def estados_com_etiqueta(etiqueta: str) -> tuple[str, ...]:
    """Estados (de todas as versões carregadas) marcados com a etiqueta."""
    vistos: dict[str, None] = {}
    for defn in _definicoes():
        vistos.update(dict.fromkeys(defn.estados_com_etiqueta(etiqueta)))
    return tuple(vistos)


def escolhas_de_estado() -> list[tuple[str, str]]:
    """``choices`` de estado para filtros: vigente primeiro, depois estados só de versões antigas."""
    try:
        atual = repositorio().obter(RETENCAO_IMPOSTO)
    except (DefinicaoInvalida, WorkflowNaoEncontrado):
        return []
    vistos: dict[str, str] = {}
    for defn in sorted(_definicoes(), key=lambda d: d is not atual):
        for codigo, estado in defn.estados.items():
            vistos.setdefault(codigo, estado.rotulo)
    return list(vistos.items())


def acao_disponivel(retencao, acao: str) -> bool:
    """A ação parte do estado atual da retenção (na versão gravada nela)."""
    if retencao is None or not retencao.estado:
        return False
    try:
        return retencao.workflow.definicao.transicao_por_acao(acao, retencao.estado) is not None
    except WorkflowNaoEncontrado:
        return False


def usuario_tem_papel_da_acao(usuario, acao: str) -> bool:
    """O usuário tem o papel de alguma transição com a ação, em alguma versão carregada."""
    from commons.workflow.engine import Workflow

    for defn in _definicoes():
        wf = Workflow(defn)
        if any(not t.automatica and wf.usuario_tem_papel(usuario, t.papel) for t in defn.transicoes_por_acao(acao)):
            return True
    return False
