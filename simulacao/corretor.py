"""Corretor: compara o que aconteceu no banco com o gabarito do acervo.

Na Fase 0 as políticas são "ingênuas" (não procuram defeitos). Então, para cada defeito plantado,
o corretor responde: o próprio sistema barrou ou o processo chegou a ser pago mesmo assim?
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from apps.pagamentos.domain_models import ComprovantePagamento, Processo

from .carga import Acervo
from .mesa import Rodada

# Ações do Balcão que são transições do processo (anexar documento, lançar nota etc. não contam).
TRANSICOES_DO_PROCESSO = {
    "empenhar", "avancar_para_pagamento", "enviar_para_autorizacao", "autorizar", "lancar",
    "registrar_comprovante", "conferir", "contabilizar", "aprovar_conselho", "arquivar",
}


# Estados a partir dos quais o dinheiro já saiu (selo pós-pagamento no YAML).
def _pago(processo) -> bool:
    return bool(processo.estado_def.selado)


@dataclass
class Correcao:
    caso: str
    titulo: str
    situacao: str  # CONFERE, DEFEITO_PASSOU, DIVERGE, TRAVADO, NAO_COBERTO
    estado: str = ""
    esperado: str = ""
    detalhes: list[str] = field(default_factory=list)
    defeitos: list[dict] = field(default_factory=list)  # {id, descricao, bloqueio_no_sistema, resultado}


def _decimal(valor):
    try:
        return Decimal(str(valor)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return None


def corrigir(acervo: Acervo, rodada: Rodada) -> list[Correcao]:
    ctx = rodada.contexto
    correcoes = []
    for caso in rodada.casos:
        gabarito = acervo.gabarito.get(caso.id, {})
        if caso.fluxo != "processo":
            correcoes.append(Correcao(caso.id, caso.titulo, "NAO_COBERTO",
                                      detalhes=[f"fluxo '{caso.fluxo}' fica para a próxima fase"]))
            continue
        pks = ctx.processos_do_caso.get(caso.id, [])
        processos = list(Processo.objects.filter(pk__in=pks).order_by("pk"))
        if not processos:
            falha = next((r for r in reversed(rodada.registros) if r.caso == caso.id and not r.ok), None)
            detalhes = ["o caso não virou processo no GeCap"]
            if falha:
                detalhes.append(f"última tentativa ({falha.acao}): {falha.resposta or falha.observacao}")
            correcoes.append(Correcao(caso.id, caso.titulo, "TRAVADO", estado="(sem processo)", detalhes=detalhes))
            continue
        processo = processos[0]
        desfecho = gabarito.get("desfecho", {})
        esperado = str(desfecho.get("processo") or desfecho.get("processo_novo") or "")
        c = Correcao(caso.id, caso.titulo, "CONFERE", estado=processo.rotulo_estado, esperado=esperado)

        if esperado in ("arquivado",):
            if processo.estado != esperado:
                c.situacao = "TRAVADO" if not processo.estado_def.final else "DIVERGE"
                c.detalhes.append(f"esperado '{esperado}', ficou em '{processo.rotulo_estado}'")
        elif esperado:
            c.detalhes.append(f"desfecho esperado (conferir à mão): {esperado}")

        valores = gabarito.get("valores", {}) or {}
        pago = sum((cp.valor_pago or 0 for cp in ComprovantePagamento.objects.filter(processo=processo)),
                   Decimal(0))
        for chave, obtido in (("valor_bruto", processo.valor_bruto), ("valor_liquido", processo.valor_liquido),
                              ("valor_pago", pago if pago else None)):
            alvo = _decimal(valores.get(chave)) if chave in valores else None
            if alvo is None or obtido is None:
                continue
            if _decimal(obtido) != alvo:
                c.situacao = "DIVERGE"
                c.detalhes.append(f"{chave}: esperado {alvo}, obtido {_decimal(obtido)}")

        # O sistema recusou alguma tramitação do caso por regra de negócio (não por falta de tela ou 500)?
        barreira = next((r for r in rodada.registros if r.caso == caso.id and not r.ok and r.estado_antes
                         and not r.erro_servidor and not r.sem_tela and r.estado_antes == r.estado_depois
                         and r.acao in TRANSICOES_DO_PROCESSO), None)
        valores_conferem = c.situacao == "CONFERE"
        for d in gabarito.get("defeitos", []) or []:
            defeito = acervo.defeitos.get(d, {})
            if _pago(processo) and barreira and valores_conferem:
                resultado = (f"barrado pelo sistema em '{barreira.acao}' ({barreira.resposta[:160]}) e corrigido "
                             "pelo setor antes do pagamento")
            elif _pago(processo):
                resultado = "PASSOU: o processo foi pago sem o sistema barrar"
            elif processo.estado_def.final:
                resultado = "barrado (processo encerrado sem pagamento)"
            else:
                resultado = f"processo parou em '{processo.rotulo_estado}' (ver diagnóstico)"
            c.defeitos.append({"id": d, "descricao": defeito.get("descricao", ""),
                               "bloqueio_no_sistema": defeito.get("bloqueio_no_sistema", ""), "resultado": resultado})
            if resultado.startswith("PASSOU"):
                if defeito.get("bloqueio_no_sistema") == "sim":
                    c.situacao = "DIVERGE"
                elif c.situacao == "CONFERE":
                    c.situacao = "DEFEITO_PASSOU"
        if len(processos) > 1:
            c.detalhes.append(f"{len(processos)} processos para o mesmo caso")
        correcoes.append(c)
    return correcoes
