"""Contingências sobre o motor de workflow (``workflows/contingencia.yaml``).

A contingência corrige um registro (``alvo``) fora do fluxo normal. Este módulo abre a contingência,
executa a aprovação da etapa da vez, a rejeição e o encerramento da correção, e conclui sozinho
quando a cadeia está completa. A cadeia (quais instâncias aprovam, em que ordem) está no YAML; aqui
só se pergunta à definição.

Cada tipo de alvo tem o seu aplicador (``registrar_aplicador``): processo em
``apps/pagamentos/views/helpers/contingencias.py``, diária em
``apps/verbas_indenizatorias/services/contingencia.py``.
"""

from __future__ import annotations

import logging
from collections.abc import Callable

from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError
from django.db import transaction

from commons.workflow import consultas
from commons.workflow.excecoes import TransicaoBloqueada

logger = logging.getLogger(__name__)

CONTINGENCIA = "contingencia"

# Etiquetas de estado consultadas pelo código (documentadas no YAML).
ATIVA = "ativa"                  # em tramitação ou em correção
LIBERA_EDICAO = "libera_edicao"  # aprovada com edição do processo liberada

# Ações chamadas pelo código. As de aprovação vêm da guarda ``etapa_da_vez`` do YAML.
ACAO_REJEITAR = "rejeitar"
ACAO_ENCERRAR_CORRECAO = "encerrar_correcao"
ACOES_CONCLUSAO = ("concluir", "concluir_liberando_edicao")  # automáticas, uma por caminho
ACOES_CONTINGENCIA = {ACAO_REJEITAR, ACAO_ENCERRAR_CORRECAO, *ACOES_CONCLUSAO}
ROTA_PAINEL = "pagamentos:contingencias_list"

# Modelo do alvo → função(contingencia) que aplica ``dados_propostos``; levanta ValidationError.
_APLICADORES: dict[type, Callable] = {}
# Modelo do alvo → função(alvo, dados_propostos) que normaliza e devolve (dados, dados_anteriores).
_PREPARADORES: dict[type, Callable] = {}


def registrar_aplicador(modelo, *, preparar: Callable, aplicar: Callable) -> None:
    """Declara como um tipo de registro é corrigido por contingência."""
    _PREPARADORES[modelo] = preparar
    _APLICADORES[modelo] = aplicar


# ---------------------------------------------------------------- consultas
def estados_com_etiqueta(etiqueta: str) -> tuple[str, ...]:
    return consultas.estados_com_etiqueta(CONTINGENCIA, etiqueta)


def escolhas_de_estado() -> list[tuple[str, str]]:
    return consultas.escolhas_de_estado(CONTINGENCIA)


def ativas(queryset):
    return queryset.filter(estado__in=estados_com_etiqueta(ATIVA))


def _etapas(contingencia) -> list[str]:
    """Ordem das etapas de aprovação, tirada da guarda ``etapa_da_vez`` da definição do registro."""
    for t in contingencia.workflow.definicao.transicoes.values():
        for ref in t.guardas:
            if ref.nome == "etapa_da_vez":
                return list(ref.params.get("etapas", []))
    return []


def _registradas(contingencia) -> set[str]:
    from commons.workflow.models import TransicaoRegistro

    return set(TransicaoRegistro.do_objeto(contingencia).values_list("transicao", flat=True))


def etapas_aplicaveis(contingencia) -> list[str]:
    """Etapas de aprovação que valem para esta contingência agora (``quando`` da transição)."""
    wf = contingencia.workflow
    return [e for e in _etapas(contingencia)
            if e in wf.definicao.transicoes and wf._condicoes_ok(contingencia, wf.definicao.transicoes[e].quando)]


def etapas_pendentes(contingencia) -> list[str]:
    feitas = _registradas(contingencia)
    return [e for e in etapas_aplicaveis(contingencia) if e not in feitas]


def etapa_da_vez(contingencia) -> str | None:
    """Código da próxima aprovação (None se não há etapa pendente ou a contingência não está em análise)."""
    wf = contingencia.workflow
    pendentes = etapas_pendentes(contingencia)
    if not pendentes or not wf.definicao.transicoes[pendentes[0]].parte_de(contingencia.estado):
        return None
    return pendentes[0]


def cadeia(contingencia) -> list[str]:
    """Rótulos das etapas aplicáveis, para mostrar ao usuário."""
    defn = contingencia.workflow.definicao
    return [defn.transicoes[e].rotulo for e in etapas_aplicaveis(contingencia)]


def pode_decidir(contingencia, usuario) -> bool:
    """O usuário tem o papel da etapa da vez (a tela só oferece aprovar/rejeitar a ele)."""
    etapa = etapa_da_vez(contingencia)
    if etapa is None:
        return False
    wf = contingencia.workflow
    return wf.usuario_tem_papel(usuario, wf.definicao.transicoes[etapa].papel)


def pode_encerrar_correcao(contingencia, usuario) -> bool:
    return consultas.usuario_pode(usuario, contingencia, ACAO_ENCERRAR_CORRECAO)


def processo_do_alvo(alvo):
    from apps.pagamentos.domain_models import Processo

    if isinstance(alvo, Processo):
        return alvo
    return getattr(alvo, "processo", None)


def sincronizar_processo(processo) -> None:
    """``em_contingencia`` do processo = há contingência dele com edição liberada (aprovada, em correção)."""
    if processo is None:
        return
    liberado = processo.contingencias.filter(estado__in=estados_com_etiqueta(LIBERA_EDICAO)).exists()
    if processo.em_contingencia != liberado:
        processo.em_contingencia = liberado
        processo.save(update_fields=["em_contingencia"])


# ---------------------------------------------------------------- ações
def abrir(*, alvo, usuario, justificativa: str, dados_propostos: dict | None = None,
          liberar_edicao: bool = False, valor_a_receber=None):
    """Abre a contingência em análise. Levanta ``ValidationError`` para dados inválidos."""
    from apps.pagamentos.domain_models import ContingenciaProcessual

    justificativa = (justificativa or "").strip()
    if not justificativa:
        raise ValidationError("A justificativa é obrigatória.")
    preparar = _PREPARADORES.get(type(alvo))
    if preparar is None:
        raise ValidationError(f"{alvo._meta.verbose_name} não pode ser corrigido por contingência.")
    dados, anteriores = preparar(alvo, dados_propostos or {})
    if not dados and not liberar_edicao:
        raise ValidationError("Informe ao menos um campo a corrigir ou peça a liberação da edição do processo.")
    processo = processo_do_alvo(alvo)
    if liberar_edicao and processo is None:
        raise ValidationError("Só há edição a liberar quando o registro está num processo.")
    contingencia = ContingenciaProcessual(
        processo=processo, content_type=ContentType.objects.get_for_model(alvo), object_id=alvo.pk,
        valor_a_receber=valor_a_receber, solicitante=usuario, justificativa=justificativa,
        dados_propostos=dados, dados_anteriores=anteriores, liberar_edicao=liberar_edicao,
    )
    contingencia.iniciar_fluxo(usuario)
    logger.info("mutation=abrir_contingencia contingencia_id=%s alvo=%s user_id=%s",
                contingencia.pk, contingencia.alvo_rotulo, getattr(usuario, "pk", None))
    return contingencia


def _concluir_se_completa(contingencia, usuario) -> None:
    """Executa a conclusão automática que se aplica, se todas as etapas estiverem registradas."""
    wf = contingencia.workflow
    for acao in ACOES_CONCLUSAO:
        transicao = wf.definicao.transicao_por_acao(acao, contingencia.estado)
        if transicao is None or not wf._condicoes_ok(contingencia, transicao.quando):
            continue
        if wf.verificar(contingencia, transicao.codigo, usuario):
            return  # ainda há etapa pendente
        contingencia.transicionar(acao, usuario, justificativa="Cadeia de aprovação completa.", automatica=True)
        return


def aprovar(contingencia, usuario, parecer: str = ""):
    """Registra a aprovação da etapa da vez e, completa a cadeia, aplica a correção.

    Tudo numa transação: se a aplicação falhar, a aprovação também é desfeita. Levanta
    ``TransicaoBloqueada`` com as mensagens para o usuário.
    """
    etapa = etapa_da_vez(contingencia)
    if etapa is None:
        raise TransicaoBloqueada(["Não há aprovação pendente nesta contingência."])
    with transaction.atomic():
        contingencia.transicionar(etapa, usuario, justificativa=parecer)
        contingencia.refresh_from_db()
        _concluir_se_completa(contingencia, usuario)
    contingencia.refresh_from_db()
    return contingencia


def rejeitar(contingencia, usuario, parecer: str):
    contingencia.transicionar(ACAO_REJEITAR, usuario, justificativa=parecer)
    return contingencia


def encerrar_correcao(contingencia, usuario, nota: str = ""):
    contingencia.transicionar(ACAO_ENCERRAR_CORRECAO, usuario, justificativa=nota)
    return contingencia


def aplicar(contingencia) -> None:
    """Aplica ``dados_propostos`` ao alvo (efeito da conclusão). Levanta ``ValidationError``."""
    alvo = contingencia.alvo
    aplicador = _APLICADORES.get(type(alvo))
    if aplicador is None:
        raise ValidationError(f"Sem aplicador de contingência para {alvo._meta.verbose_name}.")
    if contingencia.dados_propostos:
        aplicador(contingencia)
    processo = processo_do_alvo(alvo)
    sincronizar_processo(processo)
    if processo is not None:
        # Processo já registrado no sistema de processos: a contingência vira documento complementar.
        from apps.pagamentos.integracao_sistema_processos import achado_posterior

        achado_posterior(processo, titulo="Contingência aprovada",
                         texto=f"Contingência #{contingencia.pk}: {contingencia.justificativa}")


def etiquetas_alcancadas(alvo) -> set[str]:
    """Etiquetas do estado atual do alvo e, se ele estiver num processo, do estado do processo."""
    etiquetas: set[str] = set()
    for obj in (alvo, processo_do_alvo(alvo)):
        if obj is None or not getattr(obj, "estado", ""):
            continue
        try:
            etiquetas |= set(obj.estado_def.etiquetas)
        except TransicaoBloqueada:
            continue
    return etiquetas
