"""Consultas do processo de pagamento à definição de workflow (``workflows/processo_pagamento.yaml``).

O código de ``apps/pagamentos`` (e quem integra com processos) pergunta à definição em vez de
fixar códigos de estado, de transição ou de painel:

* **ações** (``acao:`` da transição; padrão = código): ``origens("lancar")``, ``destinos("autorizar")``,
  ``acao_disponivel(processo, "cancelar")``. Renomear o código no YAML não quebra a tela, e uma
  instalação sem a ação simplesmente não oferece a tela/botão.
* **etiquetas** de estado (``etiquetas: [pre_autorizacao]``) para agrupamentos de negócio;
* ``selado`` (pós-pagamento) e ``bloqueio`` do estado.

As consultas de conjunto juntam todas as versões carregadas: um processo da v1 continua sendo
reconhecido depois que a v2 vira a vigente.
"""

from __future__ import annotations

from commons.workflow.carregador import repositorio
from commons.workflow.definicao import Definicao, Transicao
from commons.workflow.excecoes import DefinicaoInvalida, WorkflowNaoEncontrado

PROCESSO_PAGAMENTO = "processo_pagamento"

# Ações e telas que as telas especializadas de apps/pagamentos usam. Ausentes na definição, o
# system check avisa (workflow.W001/W002) e as telas respondem "não configurada".
ACOES_USADAS = {
    "empenhar", "converter_extraorcamentario", "avancar_para_pagamento", "enviar_para_autorizacao",
    "autorizar", "recusar_autorizacao", "lancar", "desfazer_lancamento", "registrar_comprovante",
    "conferir", "contabilizar", "recusar_contabilizacao", "aprovar_conselho", "recusar_conselho",
    "arquivar", "cancelar", "cancelar_por_vinculo",
}
ROTAS_USADAS = {
    "pagamentos:a_empenhar_list", "pagamentos:contas_a_pagar_list", "pagamentos:painel_autorizacao",
    "pagamentos:lancamento_bancario_list", "pagamentos:painel_comprovantes", "pagamentos:conferencia_list",
    "pagamentos:contabilizacao_list", "pagamentos:conselho_list", "pagamentos:arquivamento_list",
}

# Etiquetas de estado que o código consulta (documentadas no YAML do CRECI-SC).
PRE_AUTORIZACAO = "pre_autorizacao"            # aceita vincular/desvincular verbas e retenção tardia
ACEITA_RETENCAO_TARDIA = "aceita_retencao_tardia"
ENTRADA_PAGAMENTO = "entrada_pagamento"        # estado de entrada de processo sem empenho (e impostos)
APROVADO_CONSELHO = "aprovado_conselho"        # contingência exige também o conselho fiscal


def _definicoes() -> list[Definicao]:
    try:
        return repositorio().versoes(PROCESSO_PAGAMENTO)
    except (DefinicaoInvalida, WorkflowNaoEncontrado):
        return []


def vigente() -> Definicao:
    return repositorio().obter(PROCESSO_PAGAMENTO)


def definicao_do(processo) -> Definicao:
    """Definição que governa o processo (a versão gravada nele)."""
    from commons.workflow.api import get_workflow

    return get_workflow(processo).definicao


def _uniao(fn) -> tuple[str, ...]:
    vistos: dict[str, None] = {}
    for defn in _definicoes():
        vistos.update(dict.fromkeys(fn(defn)))
    return tuple(vistos)


def estados_com_etiqueta(etiqueta: str) -> tuple[str, ...]:
    return _uniao(lambda d: d.estados_com_etiqueta(etiqueta))


def estados_selados() -> tuple[str, ...]:
    return _uniao(lambda d: d.estados_selados())


def estados_finais() -> tuple[str, ...]:
    return _uniao(lambda d: [c for c, e in d.estados.items() if e.final])


def estados_encerrados_sem_pagamento() -> tuple[str, ...]:
    """Estados finais sem selo de pós-pagamento (ex.: cancelado/anulado): o pagamento não aconteceu."""
    return _uniao(lambda d: [c for c, e in d.estados.items() if e.final and not e.selado])


def origens(acao: str) -> tuple[str, ...]:
    """Estados (de qualquer versão) de onde parte a ação; vazio se nenhuma versão a tem."""
    return _uniao(lambda d: d.origens_da_acao(acao))


def destinos(acao: str) -> tuple[str, ...]:
    return _uniao(lambda d: d.destinos_da_acao(acao))


def transicao_da_acao(processo, acao: str) -> Transicao | None:
    """Transição da ação que parte do estado atual do processo (na versão dele)."""
    try:
        return definicao_do(processo).transicao_por_acao(acao, processo.estado)
    except WorkflowNaoEncontrado:
        return None


def acao_disponivel(processo, acao: str) -> bool:
    return transicao_da_acao(processo, acao) is not None


def usuario_pode(usuario, acao: str, processo=None) -> bool:
    """Usuário tem o papel de alguma transição com a ação (do estado do processo, se informado)."""
    from commons.workflow.engine import Workflow

    if processo is not None:
        transicao = transicao_da_acao(processo, acao)
        return transicao is not None and Workflow(definicao_do(processo)).usuario_tem_papel(usuario, transicao.papel)
    for defn in _definicoes():
        wf = Workflow(defn)
        if any(wf.usuario_tem_papel(usuario, t.papel) for t in defn.transicoes_por_acao(acao)):
            return True
    return False


def rotulo_acao(acao: str, padrao: str = "") -> str:
    try:
        t = vigente().transicao_por_acao(acao)
    except (DefinicaoInvalida, WorkflowNaoEncontrado):
        t = None
    return t.rotulo if t else padrao


def rotulos_estados(codigos) -> str:
    """Rótulos (da vigente; código se o estado só existir em versão anterior), separados por ' / '."""
    try:
        estados = vigente().estados
    except (DefinicaoInvalida, WorkflowNaoEncontrado):
        estados = {}
    return " / ".join(estados[c].rotulo if c in estados else c for c in codigos)


def estado_de_entrada(etiqueta: str = ENTRADA_PAGAMENTO) -> str | None:
    """Estado de entrada (``entrada: true``) da vigente marcado com a etiqueta; ``None`` = inicial."""
    defn = vigente()
    return next((e.codigo for e in defn.estados_de_entrada if etiqueta in e.etiquetas and not e.inicial), None)


def escolhas_de_estado() -> list[tuple[str, str]]:
    """``choices`` de estado para filtros: vigente primeiro, depois estados só de versões antigas."""
    vistos: dict[str, str] = {}
    for defn in sorted(_definicoes(), key=lambda d: d is not vigente()):
        for codigo, estado in defn.estados.items():
            vistos.setdefault(codigo, estado.rotulo)
    return list(vistos.items())


def esta_selado(processo) -> bool:
    """Processo em estado ``selado`` na versão dele (selo pós-pagamento)."""
    try:
        return definicao_do(processo).estados[processo.estado].selado
    except (KeyError, WorkflowNaoEncontrado):
        return False
