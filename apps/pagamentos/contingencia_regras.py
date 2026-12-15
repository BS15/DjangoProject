"""Blocos de domínio do workflow ``contingencia`` (importado por ``apps/pagamentos/workflow_regras.py``).

Quais blocos valem em cada transição está em ``workflows/contingencia.yaml``; aqui só a regra.
"""

from __future__ import annotations

from django.conf import settings

from apps.pagamentos import contingencias
from commons.workflow.registro import condicao, efeito, guarda, registrar_uso

registrar_uso(contingencias.CONTINGENCIA, acoes=contingencias.ACOES_CONTINGENCIA, rotas={contingencias.ROTA_PAINEL})


def _registrar_processo():
    from apps.pagamentos.domain_models import Processo
    from apps.pagamentos.views.helpers.contingencias import (
        aplicar_contingencia_processo,
        preparar_contingencia_processo,
    )

    contingencias.registrar_aplicador(
        Processo, preparar=preparar_contingencia_processo, aplicar=aplicar_contingencia_processo,
    )


_registrar_processo()


@condicao("alvo_alcancou", "O registro corrigido (ou o processo dele) já está num estado com a etiqueta.")
def alvo_alcancou(obj, *, etiqueta: str):
    alvo = obj.alvo
    return alvo is not None and etiqueta in contingencias.etiquetas_alcancadas(alvo)


@guarda("etapa_da_vez", "As aprovações seguem a ordem de ``etapas``; cada uma uma vez.")
def etapa_da_vez(obj, *, etapa: str, etapas: list):
    pendentes = contingencias.etapas_pendentes(obj)
    if etapa not in pendentes:
        return ["Esta aprovação já foi registrada ou não se aplica a esta contingência."]
    if pendentes[0] != etapa:
        rotulo = obj.workflow.definicao.transicoes[pendentes[0]].rotulo
        return [f"Aguarde a etapa anterior: {rotulo}."]
    return []


@guarda("etapas_concluidas", "Todas as aprovações aplicáveis à contingência foram registradas.")
def etapas_concluidas(obj, *, etapas: list):
    pendentes = contingencias.etapas_pendentes(obj)
    if not pendentes:
        return []
    rotulos = ", ".join(obj.workflow.definicao.transicoes[e].rotulo for e in pendentes)
    return [f"Aprovações pendentes: {rotulos}."]


@guarda("usuario_da_etapa_da_vez", "Quem age tem o papel da aprovação pendente (rejeição na sua etapa).")
def usuario_da_etapa_da_vez(obj, *, etapas: list, usuario=None):
    etapa = contingencias.etapa_da_vez(obj)
    if etapa is None:
        return ["Não há etapa de análise pendente nesta contingência."]
    wf = obj.workflow
    if wf.usuario_tem_papel(usuario, wf.definicao.transicoes[etapa].papel):
        return []
    return [f"A contingência aguarda a etapa \"{wf.definicao.transicoes[etapa].rotulo}\", que não é sua."]


@guarda("aprovador_nao_e_solicitante", "Quem abriu a contingência não a aprova (ligada por configuração).")
def aprovador_nao_e_solicitante(obj, *, ligada_por: str = "", usuario=None):
    if ligada_por and not getattr(settings, ligada_por, False):
        return []
    if getattr(usuario, "pk", None) and usuario.pk == obj.solicitante_id:
        return ["Segregação de funções: quem abriu a contingência não a aprova."]
    return []


@efeito("aplicar_contingencia", "Aplica ao registro corrigido os dados propostos na contingência.")
def aplicar_contingencia(obj, *, contexto):
    contingencias.aplicar(obj)


@efeito("sincronizar_processo_em_contingencia", "Atualiza a liberação de edição do processo afetado.")
def sincronizar_processo_em_contingencia(obj, *, contexto):
    contingencias.sincronizar_processo(obj.processo)
