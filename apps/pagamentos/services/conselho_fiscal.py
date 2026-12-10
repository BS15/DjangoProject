"""Conselho Fiscal com vários membros: pauta do período, distribuição, impedimento e análise.

Regras (plano de integração, seções 7.3 e 7.8):

* **Pauta completa:** a pauta automática traz todos os processos aguardando o Conselho pagos no
  período da reunião; nenhum fica de fora sem justificativa.
* **Distribuição:** igual (quantidade e valor equilibrados) ou manual. Um conselheiro **nunca**
  relata processo em que é beneficiário (diária, jeton, reembolso, suprimento ou credor do processo).
* **Autoridade competente:** só membro com mandato vigente e sem impedimento registra a análise, e
  só a do processo de que é relator.
* **100%:** a reunião só é concluída com todos os processos da pauta analisados e apreciados.

Com ``CONSELHO_FISCAL_ANALISE_POR_RELATOR`` ligada (CRECI-SC), aprovar ou recusar um processo no
Conselho exige a análise do relator registrada (guarda ``analise_conselho_registrada``).
"""

from __future__ import annotations

import logging
from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.pagamentos import fluxo
from apps.pagamentos.domain_models import (
    AnaliseConselho,
    MembroConselhoFiscal,
    Processo,
    ReuniaoConselhoFiscal,
    StatusReuniaoConselho,
)
from apps.pagamentos.services import risco_conselho

logger = logging.getLogger(__name__)

REUNIAO_ATIVA = (StatusReuniaoConselho.AGENDADA, StatusReuniaoConselho.EM_ANALISE)
RELACOES_BENEFICIARIO = (
    ("diarias", "beneficiario__usuario_id"),
    ("reembolsos_combustivel", "beneficiario__usuario_id"),
    ("jetons", "beneficiario__usuario_id"),
    ("auxilios_representacao", "beneficiario__usuario_id"),
    ("suprimentos", "suprido__usuario_id"),
)


def _exigir_ativa(reuniao):
    if reuniao.status not in REUNIAO_ATIVA:
        raise ValidationError(f"A {reuniao} está concluída e não aceita alterações.")


# ------------------------------------------------------------------------------------------ impedimento
def usuarios_beneficiarios(processo: Processo) -> set[int]:
    """Usuários que recebem dinheiro no processo (credor e beneficiários das verbas/suprimento vinculados)."""
    usuarios = set()
    if processo.credor_id and processo.credor.usuario_id:
        usuarios.add(processo.credor.usuario_id)
    for relacao, campo in RELACOES_BENEFICIARIO:
        gerenciador = getattr(processo, relacao, None)
        if gerenciador is None:
            continue
        usuarios.update(u for u in gerenciador.values_list(campo, flat=True) if u)
    return usuarios


def impedido(membro: MembroConselhoFiscal, processo: Processo) -> bool:
    return membro.usuario_id in usuarios_beneficiarios(processo)


def pode_presidir(usuario) -> bool:
    """Presidência do Conselho (ou quem tem a permissão): cadastra membros, monta e distribui a pauta, conclui."""
    if not getattr(usuario, "is_authenticated", False):
        return False
    if usuario.has_perm("pagamentos.pode_presidir_conselho"):
        return True
    membro = membro_do_usuario(usuario)
    return bool(membro and membro.funcao == MembroConselhoFiscal.PRESIDENTE)


def membro_do_usuario(usuario, data=None) -> MembroConselhoFiscal | None:
    if not getattr(usuario, "pk", None):
        return None
    return MembroConselhoFiscal.objects.vigentes(data).filter(usuario=usuario).first()


# ---------------------------------------------------------------------------------------------- pauta
def garantir_analises(reuniao: ReuniaoConselhoFiscal) -> int:
    """Cria a análise (pendente, sem relator) de cada processo da pauta que ainda não tem."""
    existentes = set(reuniao.analises.values_list("processo_id", flat=True))
    novos = [AnaliseConselho(reuniao=reuniao, processo_id=pk)
             for pk in reuniao.processos_em_pauta.values_list("pk", flat=True) if pk not in existentes]
    AnaliseConselho.objects.bulk_create(novos)
    return len(novos)


def preparar_pauta(reuniao: ReuniaoConselhoFiscal) -> dict:
    """Cria as análises que faltam, pontua o risco e aplica o modo de revisão (integral ou amostra)."""
    garantir_analises(reuniao)
    return risco_conselho.selecionar(reuniao)


def processos_do_periodo(reuniao: ReuniaoConselhoFiscal):
    """Processos aguardando o Conselho, pagos no período da reunião, ainda sem reunião."""
    if not (reuniao.periodo_inicio and reuniao.periodo_fim):
        raise ValidationError("Informe o período (pagamentos de/até) da reunião para montar a pauta do período.")
    return Processo.objects.filter(
        estado__in=fluxo.origens("aprovar_conselho"),
        reuniao_conselho__isnull=True,
        data_pagamento__gte=reuniao.periodo_inicio,
        data_pagamento__lte=reuniao.periodo_fim,
    )


def montar_pauta_do_periodo(reuniao: ReuniaoConselhoFiscal, usuario) -> int:
    """Inclui na pauta **todos** os processos do período (disponibilização completa)."""
    _exigir_ativa(reuniao)
    with transaction.atomic():
        ids = list(processos_do_periodo(reuniao).select_for_update().values_list("pk", flat=True))
        Processo.objects.filter(pk__in=ids).update(reuniao_conselho=reuniao)
        preparar_pauta(reuniao)
    logger.info("mutation=montar_pauta_periodo reuniao_id=%s incluidos=%s user_id=%s", reuniao.pk, len(ids),
                getattr(usuario, "pk", None))
    return len(ids)


def fora_da_pauta(reuniao: ReuniaoConselhoFiscal):
    """Processos do período que ainda não estão na pauta desta reunião (deveria ser vazio)."""
    if not (reuniao.periodo_inicio and reuniao.periodo_fim):
        return Processo.objects.none()
    return processos_do_periodo(reuniao)


# ------------------------------------------------------------------------------------------- distribuição
def membros_da_distribuicao(reuniao: ReuniaoConselhoFiscal):
    data = reuniao.data_reuniao or timezone.localdate()
    return list(MembroConselhoFiscal.objects.vigentes(data).filter(participa_distribuicao=True)
                .select_related("usuario").order_by("pk"))


def distribuir(reuniao: ReuniaoConselhoFiscal, usuario, *, redistribuir: bool = False) -> dict:
    """Distribui as análises selecionadas sem relator (ou todas as pendentes, com ``redistribuir``).

    Igual: do maior para o menor valor, cada processo vai ao membro desimpedido com menos processos
    (desempate: menor valor acumulado). Por risco: do maior para o menor risco, ao membro com menor risco
    acumulado, para cada relator ter parte parecida da carga difícil. Retorna
    ``{"distribuidos": n, "sem_relator": [ids]}``.
    """
    _exigir_ativa(reuniao)
    membros = membros_da_distribuicao(reuniao)
    if not membros:
        raise ValidationError("Nenhum membro do Conselho Fiscal com mandato vigente para receber processos.")
    preparar_pauta(reuniao)
    por_risco = reuniao.criterio_distribuicao == ReuniaoConselhoFiscal.CRITERIO_RISCO
    with transaction.atomic():
        analises = reuniao.analises.select_for_update().select_related("processo__credor").filter(selecionada=True)
        if redistribuir:
            alvo = analises.filter(situacao=AnaliseConselho.PENDENTE)
            alvo.update(relator=None)
        ordem = ("-pontuacao_risco",) if por_risco else ()
        alvo = list(analises.filter(relator__isnull=True).order_by(*ordem, "-processo__valor_liquido", "processo_id"))
        # carga: [risco acumulado, quantidade, valor]; "igual" ignora o risco, "risco" o equilibra primeiro.
        carga = {m.pk: [0, 0, Decimal(0)] for m in membros}
        for a in analises.filter(relator__isnull=False).select_related("processo"):
            if a.relator_id in carga:
                carga[a.relator_id][0] += a.pontuacao_risco
                carga[a.relator_id][1] += 1
                carga[a.relator_id][2] += a.processo.valor_liquido or 0

        def chave(m):
            risco, quantidade, valor = carga[m.pk]
            return (risco, quantidade, valor, m.pk) if por_risco else (quantidade, valor, m.pk)

        sem_relator = []
        for analise in alvo:
            beneficiarios = usuarios_beneficiarios(analise.processo)
            candidatos = [m for m in membros if m.usuario_id not in beneficiarios]
            if not candidatos:
                sem_relator.append(analise.processo_id)
                continue
            escolhido = min(candidatos, key=chave)
            analise.relator = escolhido
            analise.save(update_fields=["relator"])
            carga[escolhido.pk][0] += analise.pontuacao_risco
            carga[escolhido.pk][1] += 1
            carga[escolhido.pk][2] += analise.processo.valor_liquido or 0
    logger.info("mutation=distribuir_pauta reuniao_id=%s distribuidos=%s sem_relator=%s user_id=%s", reuniao.pk,
                len(alvo) - len(sem_relator), sem_relator, getattr(usuario, "pk", None))
    return {"distribuidos": len(alvo) - len(sem_relator), "sem_relator": sem_relator}


def atribuir_relator(analise: AnaliseConselho, membro: MembroConselhoFiscal, usuario) -> AnaliseConselho:
    """Distribuição manual (presidência): troca o relator de uma análise ainda não concluída."""
    _exigir_ativa(analise.reuniao)
    if analise.concluida:
        raise ValidationError("Análise já registrada: o relator não pode ser trocado.")
    if not analise.selecionada:
        raise ValidationError(f"O processo #{analise.processo_id} está fora da amostra e não recebe relator.")
    if not membro.vigente_em(analise.reuniao.data_reuniao or timezone.localdate()):
        raise ValidationError(f"{membro} não tem mandato vigente.")
    if impedido(membro, analise.processo):
        raise ValidationError(f"{membro} é beneficiário do processo #{analise.processo_id}: está impedido de relatá-lo.")
    analise.relator = membro
    analise.save(update_fields=["relator"])
    return analise


def carga_por_relator(reuniao: ReuniaoConselhoFiscal) -> list[dict]:
    """Quantidade, valor e progresso de cada relator na reunião (inclui "sem relator")."""
    linhas = {}
    for a in reuniao.analises.filter(selecionada=True).select_related("relator__usuario", "processo"):
        chave = a.relator_id or 0
        linha = linhas.setdefault(chave, {"relator": a.relator, "total": 0, "valor": Decimal(0), "concluidas": 0,
                                          "diligencias": 0})
        linha["total"] += 1
        linha["valor"] += a.processo.valor_liquido or 0
        linha["concluidas"] += int(a.concluida)
        linha["diligencias"] += int(a.situacao == AnaliseConselho.DILIGENCIA)
    return sorted(linhas.values(), key=lambda linha: (linha["relator"] is None, str(linha["relator"] or "")))


# ---------------------------------------------------------------------------------------------- análise
def registrar_abertura(processo: Processo, usuario) -> None:
    """Grava que o relator abriu o processo (evidência de apreciação). Silencioso se não for o relator."""
    membro = membro_do_usuario(usuario)
    if membro is None or not processo.reuniao_conselho_id:
        return
    agora = timezone.now()
    analise = AnaliseConselho.objects.filter(reuniao_id=processo.reuniao_conselho_id, processo=processo,
                                             relator=membro).first()
    if analise is None:
        return
    campos = {"aberto_por_ultimo_em": agora}
    if analise.aberto_pela_primeira_vez_em is None:
        campos["aberto_pela_primeira_vez_em"] = agora
    AnaliseConselho.objects.filter(pk=analise.pk).update(**campos)


def registrar_analise(analise: AnaliseConselho, *, situacao: str, observacao: str, usuario) -> AnaliseConselho:
    """O relator registra a análise do processo. Ressalva e diligência exigem observação."""
    _exigir_ativa(analise.reuniao)
    if situacao not in dict(AnaliseConselho.SITUACAO_CHOICES) or situacao == AnaliseConselho.PENDENTE:
        raise ValidationError("Escolha a situação da análise.")
    membro = membro_do_usuario(usuario)
    if membro is None:
        raise PermissionDenied("Só membro do Conselho Fiscal com mandato vigente registra análise.")
    if analise.relator_id != membro.pk:
        raise PermissionDenied(f"O relator do processo #{analise.processo_id} é {analise.relator or 'a definir'}.")
    if impedido(membro, analise.processo):
        raise PermissionDenied("Você é beneficiário deste processo e está impedido de analisá-lo.")
    observacao = (observacao or "").strip()
    if situacao != AnaliseConselho.SEM_RESSALVAS and not observacao:
        raise ValidationError("Descreva a ressalva ou o esclarecimento pedido na diligência.")
    analise.situacao = situacao
    analise.observacao = observacao
    analise.analisado_por = usuario
    analise.analisado_em = timezone.now()
    analise.save(update_fields=["situacao", "observacao", "analisado_por", "analisado_em"])
    reuniao = analise.reuniao
    if reuniao.status == StatusReuniaoConselho.AGENDADA:
        reuniao.status = StatusReuniaoConselho.EM_ANALISE
        reuniao.save(update_fields=["status"])
    logger.info("mutation=registrar_analise_conselho analise_id=%s processo_id=%s situacao=%s user_id=%s",
                analise.pk, analise.processo_id, situacao, usuario.pk)
    return analise


def pendencias_para_concluir(reuniao: ReuniaoConselhoFiscal) -> list[str]:
    """O que impede concluir a reunião (vazio = pode concluir)."""
    garantir_analises(reuniao)
    erros = []
    faltam = reuniao.analises.filter(selecionada=True).exclude(situacao__in=AnaliseConselho.SITUACOES_CONCLUSIVAS)
    if faltam.exists():
        ids = ", ".join(f"#{pk}" for pk in faltam.values_list("processo_id", flat=True)[:20])
        erros.append(f"{faltam.count()} processo(s) sem análise conclusiva (pendente ou em diligência): {ids}.")
    sem_relator = reuniao.analises.filter(selecionada=True, relator__isnull=True)
    if sem_relator.exists():
        erros.append(f"{sem_relator.count()} processo(s) sem relator.")
    aguardando = reuniao.processos_em_pauta.filter(estado__in=fluxo.origens("aprovar_conselho"))
    if aguardando.exists():
        erros.append(f"{aguardando.count()} processo(s) da pauta ainda aguardam a deliberação (aprovar/recusar).")
    fora = fora_da_pauta(reuniao)
    if fora.exists():
        erros.append(f"{fora.count()} processo(s) pagos no período ainda estão fora da pauta.")
    return erros


def concluir_reuniao(reuniao: ReuniaoConselhoFiscal, usuario) -> ReuniaoConselhoFiscal:
    _exigir_ativa(reuniao)
    erros = pendencias_para_concluir(reuniao)
    if erros:
        raise ValidationError(erros)
    reuniao.status = StatusReuniaoConselho.CONCLUIDA
    reuniao.concluida_em = timezone.now()
    reuniao.concluida_por = usuario
    reuniao.save(update_fields=["status", "concluida_em", "concluida_por"])
    return reuniao


def registrar_parecer(reuniao: ReuniaoConselhoFiscal, *, numero: str, arquivo, usuario) -> int:
    """Parecer assinado (ICP) do Conselho: anexa à reunião, aprova em lote e conclui a reunião.

    Exige 100% da pauta analisada (só a deliberação pode faltar: é o que o parecer faz). Cada processo
    aguardando o Conselho recebe ``aprovar_conselho`` pelo motor, com o número do parecer na trilha; com
    ressalva, segue apreciado com a ressalva registrada na análise. Tudo numa transação: se um processo
    falhar, nada é aprovado. Retorna quantos processos foram aprovados.
    """
    from commons.workflow.excecoes import TransicaoBloqueada
    from commons.workflow.models import TransicaoRegistro

    _exigir_ativa(reuniao)
    numero = (numero or "").strip()
    if not numero:
        raise ValidationError("Informe o número do parecer.")
    if not arquivo:
        raise ValidationError("Anexe o PDF do parecer assinado.")
    if not str(getattr(arquivo, "name", "")).lower().endswith(".pdf"):
        raise ValidationError("O parecer assinado deve ser um PDF.")
    garantir_analises(reuniao)
    bloqueios = [e for e in pendencias_para_concluir(reuniao) if "aguardam a deliberação" not in e]
    if bloqueios:
        raise ValidationError(bloqueios)
    diligencias = reuniao.analises.filter(situacao=AnaliseConselho.DILIGENCIA)
    if diligencias.exists():
        raise ValidationError("Há processos em diligência: resolva antes de registrar o parecer.")

    aprovados = 0
    with transaction.atomic():
        processos = reuniao.processos_em_pauta.select_for_update().filter(
            estado__in=fluxo.origens("aprovar_conselho")).order_by("pk")
        for processo in processos:
            try:
                processo.transicionar("aprovar_conselho", usuario)
            except TransicaoBloqueada as exc:
                raise ValidationError([f"Processo #{processo.pk}: {e}" for e in exc.erros]) from exc
            registro = TransicaoRegistro.do_objeto(processo).order_by("-criado_em", "-id").first()
            registro.dados = {**(registro.dados or {}), "parecer_conselho": numero, "reuniao": reuniao.pk}
            registro.save(update_fields=["dados"])
            aprovados += 1
        reuniao.parecer_numero = numero
        reuniao.parecer_assinado = arquivo
        reuniao.parecer_registrado_em = timezone.now()
        reuniao.parecer_registrado_por = usuario
        reuniao.save(update_fields=["parecer_numero", "parecer_assinado", "parecer_registrado_em",
                                    "parecer_registrado_por"])
        concluir_reuniao(reuniao, usuario)
    logger.info("mutation=registrar_parecer_conselho reuniao_id=%s parecer=%s aprovados=%s user_id=%s",
                reuniao.pk, numero, aprovados, usuario.pk)
    return aprovados


def totais(reuniao: ReuniaoConselhoFiscal) -> dict:
    return {
        "processos": reuniao.processos_em_pauta.count(),
        "valor": reuniao.processos_em_pauta.aggregate(t=Sum("valor_liquido"))["t"] or Decimal(0),
    }
