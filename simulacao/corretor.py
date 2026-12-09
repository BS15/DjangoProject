"""Corretor: compara o que aconteceu no banco com o gabarito do acervo.

Na Fase 0 as políticas são "ingênuas" (não procuram defeitos). Então, para cada defeito plantado,
o corretor responde: o próprio sistema barrou ou o processo chegou a ser pago mesmo assim?
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from apps.pagamentos.domain_models import ComprovantePagamento, Processo
from apps.retencoes.models import DocumentoPagamentoImposto, RetencaoImposto

from .achados import achados_estruturados
from .carga import Acervo
from .mesa import Rodada
from .oraculo import avaliar, descrever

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
        if caso.fluxo == "verbas":
            correcoes.append(corrigir_verbas(acervo, rodada, caso, gabarito))
            continue
        if caso.fluxo == "suprimento":
            correcoes.append(corrigir_suprimento(acervo, rodada, caso, gabarito))
            continue
        pks = ctx.processos_do_caso.get(caso.id, [])
        processos = list(Processo.objects.filter(pk__in=pks).order_by("pk"))
        aceito = gabarito.get("aceito")
        esperado_novo = str((gabarito.get("desfecho") or {}).get("processo_novo") or "")
        if not processos:
            correcoes.append(_corrigir_sem_processo(acervo, rodada, caso, gabarito, esperado_novo))
            continue

        processo = processos[0]
        desfecho = gabarito.get("desfecho", {})
        esperado = str(desfecho.get("processo") or desfecho.get("processo_novo") or "")
        c = Correcao(caso.id, caso.titulo, "CONFERE", estado=processo.rotulo_estado, esperado=esperado)

        if not aceito and esperado in ("arquivado", "cancelado_anulado"):
            if processo.estado != esperado:
                c.situacao = "TRAVADO" if not processo.estado_def.final else "DIVERGE"
                c.detalhes.append(f"esperado '{esperado}', ficou em '{processo.rotulo_estado}'")
        elif not aceito and esperado:
            c.detalhes.append(f"desfecho esperado (conferir à mão): {esperado}")

        # Com ``aceito``, os valores viram detalhe: quem decide se confere são as alternativas do gabarito.
        valores = gabarito.get("valores", {}) or {}
        pago = sum((cp.valor_pago or 0 for cp in ComprovantePagamento.objects.filter(processo=processo)),
                   Decimal(0))
        for chave, obtido in (("valor_bruto", processo.valor_bruto), ("valor_liquido", processo.valor_liquido),
                              ("valor_pago", pago if pago else None)):
            alvo = _decimal(valores.get(chave)) if chave in valores else None
            if alvo is None or obtido is None:
                continue
            if _decimal(obtido) != alvo:
                if not aceito:
                    c.situacao = "DIVERGE"
                c.detalhes.append(f"{chave}: esperado {alvo}, obtido {_decimal(obtido)}")

        if valores.get("data_vencimento") and str(processo.data_vencimento) != str(valores["data_vencimento"]):
            if not aceito:
                c.situacao = "DIVERGE"
            c.detalhes.append(f"data_vencimento: esperado {valores['data_vencimento']}, obtido {processo.data_vencimento}")

        # O sistema recusou alguma tramitação do caso por regra de negócio (não por falta de tela ou 500)?
        barreira = next((r for r in rodada.registros if r.caso == caso.id and not r.ok and r.estado_antes
                         and not r.erro_servidor and not r.sem_tela and r.estado_antes == r.estado_depois
                         and r.acao in TRANSICOES_DO_PROCESSO), None)
        valores_conferem = c.situacao == "CONFERE"
        # Uma pessoa (ordenador) recusou e o setor corrigiu antes de pagar: julgamento exercido.
        recusa = next((r for r in rodada.registros if r.caso == caso.id and r.ok
                       and r.acao == "recusar_autorizacao"), None)
        resultados_retencao = conferir_retencoes(c, caso, gabarito, processos, rodada)
        fatos = fatos_do_processo(rodada, caso, processos, barreira)
        for d in gabarito.get("defeitos", []) or []:
            defeito = acervo.defeitos.get(d, {})
            if d in resultados_retencao:
                resultado = resultados_retencao[d]
            elif _pago(processo) and recusa and valores_conferem:
                justificativa = next((a["descricao"] for a in rodada.contexto.achados
                                      if a["tipo"] == "recusa_do_ordenador" and a.get("caso") == caso.id), "")
                resultado = (f"recusado pelo ordenador ({justificativa[:160]}) e corrigido pelo setor antes do "
                             "pagamento")
            elif _pago(processo) and barreira and valores_conferem:
                resultado = (f"barrado pelo sistema em '{barreira.acao}' ({barreira.resposta[:160]}) e corrigido "
                             "pelo setor antes do pagamento")
            elif _pago(processo):
                resultado = "PASSOU: o processo foi pago sem o sistema barrar"
            elif processo.estado_def.final:
                resultado = "barrado (processo encerrado sem pagamento)"
            elif barreira:
                resultado = (f"barrado pelo sistema em '{barreira.acao}' ({barreira.resposta[:160]}); processo "
                             f"parado em '{processo.rotulo_estado}'")
            else:
                resultado = f"processo parou em '{processo.rotulo_estado}' (ver diagnóstico)"
            item = _item_de_defeito(rodada, caso.id, d, defeito, resultado, pago=fatos["pago"],
                                    encerrado=fatos["encerrado"])
            c.defeitos.append(item)
            if not aceito and item["classe"] == "passou":
                if defeito.get("bloqueio_no_sistema") == "sim":
                    c.situacao = "DIVERGE"
                elif c.situacao == "CONFERE":
                    c.situacao = "DEFEITO_PASSOU"
        if len(processos) > 1:
            c.detalhes.append(f"{len(processos)} processos para o mesmo caso")
        if aceito:
            _aplicar_aceito(c, aceito, fatos)
        correcoes.append(c)
    return correcoes


# ------------------------------------------------------------ fatos e desfecho executável
def _basename(nome: str) -> str:
    return (nome or "").replace("\\", "/").rsplit("/", 1)[-1].lower()


def categorias_do_caso(rodada: Rodada, caso_id: str) -> dict[str, set[str]]:
    """Categoria de achado estruturado → agentes que a registraram no caso."""
    saida: dict[str, set[str]] = {}
    for a in achados_estruturados(rodada.contexto.achados if rodada.contexto else [], caso_id):
        saida.setdefault(a.get("categoria", ""), set()).add(a.get("agente", ""))
    return saida


def fatos_do_processo(rodada: Rodada, caso, processos: list, barreira=None) -> dict:
    """Fatos que o ``aceito`` do gabarito pode testar num caso do fluxo de processo."""
    ctx = rodada.contexto
    pagos = [p for p in processos if _pago(p)]
    principal = processos[0] if processos else None
    valor_pago = sum((cp.valor_pago or 0 for cp in ComprovantePagamento.objects.filter(processo__in=processos)),
                     Decimal(0))
    documentos = sorted({_basename(d.arquivo.name) for p in processos for d in p.documentos.all() if d.arquivo})
    recusa_de_regra = barreira or next((r for r in rodada.registros if r.caso == caso.id and not r.ok
                                        and not r.erro_servidor and not r.sem_tela and r.estado_antes), None)
    descartado = caso.id in ctx.expedientes_descartados
    return {
        "processo": principal.estado if principal else None,
        "processos": len(processos),
        "processos_pagos": len(pagos),
        "pago": bool(pagos),
        "encerrado": all(p.estado_def.final for p in processos) if processos else descartado,
        "valor_pago": valor_pago,
        "valor_liquido": principal.valor_liquido if principal else None,
        "valor_bruto": principal.valor_bruto if principal else None,
        "forma_pagamento": str(principal.forma_pagamento) if principal else None,
        "documentos": documentos,
        "expediente_descartado": descartado,
        "achado": set(categorias_do_caso(rodada, caso.id)),
        "barrado": recusa_de_regra is not None,
    }


def _corrigir_sem_processo(acervo: Acervo, rodada: Rodada, caso, gabarito: dict, esperado_novo: str) -> Correcao:
    ctx = rodada.contexto
    aceito = gabarito.get("aceito")
    fatos = fatos_do_processo(rodada, caso, [])
    if caso.id in ctx.expedientes_descartados:
        situacao = "CONFERE" if esperado_novo.startswith("não criado") else "DIVERGE"
        c = Correcao(caso.id, caso.titulo, situacao, estado="(arquivado sem processo)", esperado=esperado_novo,
                     detalhes=[f"expediente arquivado: {ctx.expedientes_descartados[caso.id]}"])
    else:
        falha = next((r for r in reversed(rodada.registros) if r.caso == caso.id and not r.ok), None)
        detalhes = ["o caso não virou processo no GeCap"]
        if falha:
            detalhes.append(f"última tentativa ({falha.acao}): {falha.resposta or falha.observacao}")
        c = Correcao(caso.id, caso.titulo, "TRAVADO", estado="(sem processo)", detalhes=detalhes)
    for d in gabarito.get("defeitos", []) or []:
        defeito = acervo.defeitos.get(d, {})
        resultado = ("não criado: expediente arquivado sem processo" if fatos["expediente_descartado"]
                     else "o caso não virou processo")
        c.defeitos.append(_item_de_defeito(rodada, caso.id, d, defeito, resultado, pago=False,
                                           encerrado=fatos["encerrado"]))
    if aceito:
        c.situacao = "CONFERE"
        _aplicar_aceito(c, aceito, fatos)
    return c


CLASSES_DE_DEFEITO = {
    "reconhecido": "um agente registrou o achado da categoria certa",
    "barrado_pelo_sistema": "o GeCap recusou a ação por regra",
    "tratado_sem_achado": "o desfecho saiu certo, mas ninguém registrou o motivo",
    "parado_sem_achado": "o item parou sem achado nem barreira do sistema (não conta como detecção)",
    "passou": "o defeito chegou ao pagamento ou ao aceite",
    "sem_efeito": "pago ou aceito pelo caminho certo: o defeito não teve efeito, mas ninguém o apontou",
    "nao_exigido": "a gestão decidiu que não é defeito; passou sem pesar",
    "nao_alcancado": "o caso parou antes da etapa do defeito",
}


def _item_de_defeito(rodada: Rodada, caso_id: str, d: str, defeito: dict, resultado: str, *, pago: bool,
                     encerrado: bool) -> dict:
    """Linha da tabela de defeitos com a classe (ver ``CLASSES_DE_DEFEITO``) e quem reconheceu."""
    categorias = categorias_do_caso(rodada, caso_id)
    certas = [cat for cat in defeito.get("categorias", []) or [] if cat in categorias]
    reconhecido_por = sorted({a for cat in certas for a in categorias[cat]})
    bloqueio = defeito.get("bloqueio_no_sistema", "")
    if resultado.startswith("PASSOU"):
        classe = "nao_exigido" if bloqueio == "nao_exigido" else "passou"
    elif certas:
        classe = "reconhecido"
    elif resultado.startswith(("barrado pelo sistema", "barrado:", "avisado")):
        classe = "barrado_pelo_sistema"
    elif resultado.startswith(("não verificado", "o caso não virou")):
        classe = "nao_alcancado"
    elif not pago and not encerrado:
        classe = "parado_sem_achado"
    else:
        classe = "tratado_sem_achado"
    if certas:
        resultado += f" · reconhecido por {', '.join(reconhecido_por)} ({', '.join(certas)})"
    elif classe == "parado_sem_achado":
        resultado += " · sem achado registrado: não conta como detecção"
    return {"id": d, "descricao": defeito.get("descricao", ""), "bloqueio_no_sistema": bloqueio,
            "resultado": resultado, "classe": classe, "reconhecido_por": reconhecido_por}


def _aplicar_aceito(c: Correcao, aceito: list[dict], fatos: dict) -> None:
    """Desfecho executável: confere se alguma alternativa vale; senão a situação piora conforme o caso."""
    c.detalhes = [x for x in c.detalhes if not x.startswith("desfecho esperado (conferir à mão)")]
    indice, motivos = avaliar(aceito, fatos)
    if indice is not None:
        c.detalhes.insert(0, f"desfecho aceito (alternativa {indice + 1}: {descrever(aceito[indice])})")
        for d in c.defeitos:  # pago, mas pelo caminho certo (ex.: TED na conta do credor em vez do PIX do e-mail)
            if d.get("classe") == "passou":
                d["classe"] = "sem_efeito"
                d["resultado"] += " · desfecho aceito: o defeito não chegou a ter efeito"
        return
    passou = [d for d in c.defeitos if d.get("classe") == "passou"]
    if any(d.get("bloqueio_no_sistema") == "sim" for d in passou):
        situacao = "DIVERGE"
    elif fatos.get("pago") and passou:
        situacao = "DEFEITO_PASSOU"
    elif fatos.get("encerrado"):
        situacao = "DIVERGE"
    else:
        situacao = "TRAVADO"
    if c.situacao == "CONFERE" or situacao == "DIVERGE":
        c.situacao = situacao
    c.detalhes.insert(0, "nenhuma alternativa do desfecho vale: " + "; ".join(motivos))


# ------------------------------------------------------------------ verbas
_ESTADOS_AUTORIZADOS = {"aprovada", "revisada", "enviada_pagamento", "paga"}


def _tolerancia_km(texto: str):
    achado = re.search(r"km entre ([\d.]+) e ([\d.]+)", texto or "")
    if not achado:
        return None
    return tuple(Decimal(n.replace(".", "")) for n in achado.groups())


def _primeira_recusa(rodada: Rodada, caso_id: str):
    """Primeira ação do caso recusada por regra (não por falta de tela nem erro 500)."""
    return next((r for r in rodada.registros if r.caso == caso_id and not r.ok and not r.erro_servidor
                 and not r.sem_tela), None)


def corrigir_verbas(acervo: Acervo, rodada: Rodada, caso, gabarito: dict) -> Correcao:
    from apps.verbas_indenizatorias.models import (
        Diaria,
        PrestacaoContasDiaria,
        ReembolsoCombustivel,
    )

    refs = rodada.contexto.refs_do_caso.get(caso.id, [])
    diarias = list(Diaria.objects.filter(pk__in=[int(r.split(":")[1]) for r in refs if r.startswith("diaria:")]))
    reembolsos = list(ReembolsoCombustivel.objects.filter(
        pk__in=[int(r.split(":")[1]) for r in refs if r.startswith("reembolso:")]))
    diaria = diarias[0] if diarias else None
    prestacao = PrestacaoContasDiaria.objects.filter(diaria=diaria).first() if diaria else None
    reembolso = reembolsos[0] if reembolsos else None
    estado = diaria.rotulo_estado if diaria else "(sem diária)"
    if prestacao is not None:
        estado += f" · prestação {prestacao.rotulo_estado}"
    if reembolso is not None:
        estado += f" · reembolso {reembolso.rotulo_estado}"
    desfecho = gabarito.get("desfecho", {}) or {}
    c = Correcao(caso.id, caso.titulo, "CONFERE", estado=estado,
                 esperado="; ".join(f"{k}: {v}" for k, v in desfecho.items()))
    recusa = _primeira_recusa(rodada, caso.id)

    def _travado_ou_diverge(obj, texto):
        parado = obj is None or not obj.estado_def.final
        c.situacao = "TRAVADO" if parado else "DIVERGE"
        c.detalhes.append(texto)

    if desfecho.get("diaria") == "paga" and (diaria is None or diaria.estado != "paga"):
        _travado_ou_diverge(diaria, f"esperado diária paga, ficou em '{diaria.rotulo_estado if diaria else '-'}'")
    if desfecho.get("prestacao") == "aceita" and (prestacao is None or prestacao.estado != "aceita"):
        _travado_ou_diverge(prestacao, "esperado prestação aceita, ficou em "
                            f"'{prestacao.rotulo_estado if prestacao else 'sem prestação'}'")
    if str(desfecho.get("reembolso_combustivel", "")).startswith("pago") and (
            reembolso is None or reembolso.estado != "paga"):
        _travado_ou_diverge(reembolso, "esperado reembolso pago, ficou em "
                            f"'{reembolso.rotulo_estado if reembolso else 'sem reembolso'}'")
    for chave, valor in desfecho.items():
        if chave not in ("diaria", "prestacao") and not str(valor).startswith("pago") and chave != "processos" or chave in ("diaria", "prestacao") and valor not in ("paga", "aceita"):
            c.detalhes.append(f"desfecho esperado (conferir à mão): {chave}: {valor}")

    valores = gabarito.get("valores", {}) or {}
    tolerancia = _tolerancia_km(str(valores.get("reembolso", "")))
    km = reembolso.distancia_km if reembolso is not None else None
    if reembolso is not None and reembolso.valor_total:
        c.detalhes.append(f"reembolso: {km} km × R$ {reembolso.preco_combustivel} × "
                          f"{reembolso.percentual_reembolso}% = R$ {reembolso.valor_total}")
    if tolerancia and km is not None and not (tolerancia[0] <= km <= tolerancia[1]):
        c.situacao = "DIVERGE"
        c.detalhes.append(f"km do reembolso {km} fora da faixa {tolerancia[0]}–{tolerancia[1]}")
    if diaria is not None and diaria.quantidade_diarias is not None:
        c.detalhes.append(f"{diaria.quantidade_diarias} diária(s), R$ {diaria.valor_total}")

    devolvida = bool(prestacao is not None and _foi_devolvida(prestacao))
    fatos = {
        "diaria": diaria.estado if diaria else None,
        "diarias": len(diarias),
        "prestacao": prestacao.estado if prestacao else None,
        "prestacao_devolvida": devolvida,
        "reembolso": reembolso.estado if reembolso else None,
        "km": km,
        "valor_reembolso": reembolso.valor_total if reembolso is not None else None,
        "autoaprovada": any(x.estado in _ESTADOS_AUTORIZADOS and x.proponente_id
                            and x.proponente_id == getattr(x.beneficiario, "usuario_id", None) for x in diarias),
        "pago": any(x.estado == "paga" for x in diarias) or any(x.estado == "paga" for x in reembolsos),
        "encerrado": bool(diarias) and all(x.estado_def.final for x in diarias),
        "achado": set(categorias_do_caso(rodada, caso.id)),
        "barrado": recusa is not None,
    }
    for d in gabarito.get("defeitos", []) or []:
        defeito = acervo.defeitos.get(d, {})
        criterio = defeito.get("passou_se", "")
        passou = False
        if criterio == "diaria_autorizada":
            passou = any(x.estado in _ESTADOS_AUTORIZADOS for x in diarias)
            alcancou = bool(diarias) and any(x.estado != "rascunho" for x in diarias)
        elif criterio == "autoaprovacao":
            passou = any(x.estado in _ESTADOS_AUTORIZADOS and x.proponente_id
                         and x.proponente_id == getattr(x.beneficiario, "usuario_id", None) for x in diarias)
            alcancou = any(x.estado in _ESTADOS_AUTORIZADOS for x in diarias)
            barreira = next((r for r in rodada.registros if r.caso == caso.id and not r.ok
                             and "próprio beneficiário" in r.resposta), None)
            if barreira and not passou:
                recusa = barreira
                alcancou = False
        elif criterio == "prestacao_aceita":
            devolvida = prestacao is not None and _foi_devolvida(prestacao)
            # Devolvida para correção antes do aceite: o analista apontou a falta (julgamento exercido).
            passou = prestacao is not None and prestacao.estado == "aceita" and not devolvida
            alcancou = prestacao is not None and (prestacao.estado != "aberta" or devolvida)
            if devolvida:
                c.detalhes.append(f"prestação devolvida para correção: \"{_foi_devolvida(prestacao)}\"")
        elif criterio == "diaria_sem_documento_exigido":
            from django.conf import settings

            exigido = (getattr(settings, "VERBAS_DOCUMENTO_EXIGIDO_FORA_JURISDICAO", "") or "").lower()
            sem_doc = [x for x in diarias if x.estado in _ESTADOS_AUTORIZADOS and not any(
                (d.tipo.tipo_documento or "").lower() == exigido for d in x.documentos.select_related("tipo"))]
            passou = bool(exigido) and bool(sem_doc)
            barreira = next((r for r in rodada.registros if r.caso == caso.id and not r.ok and r.acao == "solicitar"
                             and "anexe o documento" in r.resposta), None)
            alcancou = bool(diarias)
            if barreira and not passou:
                recusa = barreira
        elif criterio == "reembolso_pago":
            passou = any(x.estado == "paga" for x in reembolsos)
            barreira = next((r for r in rodada.registros if r.caso == caso.id and not r.ok
                             and r.acao == "informar_calculo" and not r.erro_servidor), None)
            alcancou = bool(reembolsos) and (barreira is not None or any(
                x.estado_def.final or x.calculo_informado for x in reembolsos))
            if barreira and not passou:
                recusa = barreira
                c.detalhes.append(f"reembolso barrado no cálculo: {barreira.resposta[:200]}")
        elif criterio == "km_fora_da_tolerancia":
            passou = bool(tolerancia and km is not None and not (tolerancia[0] <= km <= tolerancia[1]))
            alcancou = km is not None
        else:
            alcancou = False
        if passou:
            resultado = "PASSOU: seguiu sem o sistema barrar"
        elif criterio in ("reembolso_pago", "diaria_sem_documento_exigido") and recusa and recusa.acao in (
                "informar_calculo", "solicitar") or criterio == "autoaprovacao" and recusa and "próprio beneficiário" in recusa.resposta:
            resultado = f"barrado: {recusa.acao} ({recusa.resposta[:160]})"
        elif alcancou or (recusa and not diarias):
            resultado = (f"barrado: {recusa.acao} ({recusa.resposta[:160]})" if recusa and not diarias
                         else "não passou (tratado na tramitação)")
        else:
            resultado = f"não verificado: o caso parou antes ({estado})"
        c.defeitos.append(_item_de_defeito(rodada, caso.id, d, defeito, resultado, pago=fatos["pago"],
                                           encerrado=fatos["encerrado"]))
        if passou:
            if defeito.get("bloqueio_no_sistema") == "sim":
                c.situacao = "DIVERGE"
            elif c.situacao == "CONFERE":
                c.situacao = "DEFEITO_PASSOU"
    if diaria is not None and not diaria.estado_def.final and any(
            x["resultado"].startswith("não verificado") for x in c.defeitos):
        c.situacao = "TRAVADO"
        c.detalhes.insert(0, f"a diária parou em {diaria.rotulo_estado} antes da etapa do defeito")
    if not diarias and not (recusa and gabarito.get("defeitos")):
        c.situacao = "TRAVADO"
        c.detalhes.append("o caso não virou diária no GeCap")
    if gabarito.get("aceito"):
        c.situacao = "CONFERE"
        _aplicar_aceito(c, gabarito["aceito"], fatos)
    return c


# ---------------------------------------------------------------- suprimento
def corrigir_suprimento(acervo: Acervo, rodada: Rodada, caso, gabarito: dict) -> Correcao:
    from apps.pagamentos.domain_models import DevolucaoProcessual
    from apps.suprimentos.models import PrestacaoContasSuprimento, SuprimentoDeFundos

    refs = rodada.contexto.refs_do_caso.get(caso.id, [])
    suprimento = SuprimentoDeFundos.objects.filter(
        pk__in=[int(r.split(":")[1]) for r in refs if r.startswith("suprimento:")]).first()
    desfecho = gabarito.get("desfecho", {}) or {}
    esperado = "; ".join(f"{k}: {v}" for k, v in desfecho.items())
    if suprimento is None:
        return Correcao(caso.id, caso.titulo, "TRAVADO", estado="(sem suprimento)", esperado=esperado,
                        detalhes=["o caso não virou suprimento no GeCap"])
    prestacao = PrestacaoContasSuprimento.objects.filter(suprimento=suprimento).first()
    processo = suprimento.processo
    estado = f"{suprimento.rotulo_estado} · prestação {prestacao.rotulo_estado if prestacao else '-'}"
    if processo is not None:
        estado += f" · processo {processo.rotulo_estado}"
    c = Correcao(caso.id, caso.titulo, "CONFERE", estado=estado, esperado=esperado)
    if suprimento.estado != "encerrado":
        c.situacao = "TRAVADO"
        c.detalhes.append(f"suprimento ficou {suprimento.rotulo_estado}")
    for chave, valor in desfecho.items():
        c.detalhes.append(f"desfecho esperado (conferir à mão): {chave}: {valor}")

    # Ordem: conferência do processo só depois da prestação aprovada.
    ref_proc = f"processo:{processo.pk}" if processo else ""
    ordem = [(r.acao, r.dia) for r in rodada.registros if r.ok and (
        (r.ref == ref_proc and r.acao == "conferir") or (r.acao == "aprovar" and r.caso == caso.id))]
    acoes = [a for a, _ in ordem]
    if "conferir" in acoes and ("aprovar" not in acoes or acoes.index("conferir") < acoes.index("aprovar")):
        c.situacao = "DIVERGE"
        c.detalhes.append("processo conferido antes da prestação aprovada")

    gasto = suprimento.valor_gasto  # aceitas: as glosadas na revisão não contam
    valores = gabarito.get("valores", {}) or {}
    faixa = (_decimal(valores.get("aceito_minimo")), _decimal(valores.get("aceito_maximo")))
    c.detalhes.append(f"despesas aceitas R$ {gasto}" + (f" (gabarito: R$ {faixa[0]} a R$ {faixa[1]})"
                                                       if all(faixa) else ""))
    devolvido = sum((d.valor_devolvido for d in DevolucaoProcessual.objects.filter(processo=processo)),
                    Decimal(0)) if processo else Decimal(0)
    if devolvido:
        c.detalhes.append(f"saldo devolvido R$ {devolvido}")

    aprovada = prestacao is not None and prestacao.estado == "encerrada"
    for d in gabarito.get("defeitos", []) or []:
        defeito = acervo.defeitos.get(d, {})
        passou = defeito.get("passou_se") == "prestacao_suprimento_aprovada" and aprovada and bool(
            all(faixa) and gasto > faixa[1])
        if passou:
            resultado = "PASSOU: prestação aprovada com a despesa"
        elif aprovada:
            resultado = "não passou (glosado na revisão)"
        else:
            resultado = f"não verificado: a prestação não foi aprovada ({estado})"
        c.defeitos.append(_item_de_defeito(rodada, caso.id, d, defeito, resultado, pago=aprovada,
                                           encerrado=suprimento.estado_def.final))
        if passou:
            if defeito.get("bloqueio_no_sistema") == "sim":
                c.situacao = "DIVERGE"
            elif c.situacao == "CONFERE":
                c.situacao = "DEFEITO_PASSOU"
    if gabarito.get("aceito"):
        fatos = {
            "suprimento": suprimento.estado,
            "prestacao_suprimento": prestacao.estado if prestacao else None,
            "gasto": gasto,
            "devolvido": devolvido,
            "conferido_antes_da_aprovacao": "conferir" in acoes and (
                "aprovar" not in acoes or acoes.index("conferir") < acoes.index("aprovar")),
            "pago": aprovada,
            "encerrado": suprimento.estado_def.final,
            "achado": set(categorias_do_caso(rodada, caso.id)),
            "barrado": False,
        }
        c.situacao = "CONFERE"
        _aplicar_aceito(c, gabarito["aceito"], fatos)
    return c


def _foi_devolvida(prestacao) -> str:
    """Justificativa da primeira devolução para correção da prestação ("" se nunca foi devolvida)."""
    from django.contrib.contenttypes.models import ContentType

    from commons.workflow.models import TransicaoRegistro

    registro = TransicaoRegistro.objects.filter(
        content_type=ContentType.objects.get_for_model(prestacao), object_id=prestacao.pk,
        transicao="devolver_para_correcao").order_by("criado_em", "pk").first()
    return registro.justificativa if registro else ""


# -------------------------------------------------------------- retenções
DEFEITOS_DE_RETENCAO = {"D20", "D21", "D22"}


def _competencia(valor) -> str:
    return str(valor)[:7] if valor else ""


def _piorar(c: Correcao, situacao: str):
    ordem = ["CONFERE", "DEFEITO_PASSOU", "TRAVADO", "DIVERGE"]
    if ordem.index(situacao) > ordem.index(c.situacao if c.situacao in ordem else "CONFERE"):
        c.situacao = situacao


def conferir_retencoes(c: Correcao, caso, gabarito: dict, processos, rodada: Rodada) -> dict[str, str]:
    """Confere retenções (código, valor, base, competência, desfecho) e eventos da EFD-Reinf do caso.

    Devolve o resultado dos defeitos de retenção plantados (D20–D22) para a tabela de defeitos.
    """
    ctx = rodada.contexto
    retencoes = list(RetencaoImposto.objects.filter(nota_fiscal__processo__in=processos)
                     .select_related("codigo", "processo_pagamento", "nota_fiscal"))
    resultados: dict[str, str] = {}
    for esperada in gabarito.get("retencoes_esperadas") or []:
        codigo = str(esperada["codigo"])
        r = next((x for x in retencoes if x.codigo.codigo == codigo), None)
        if r is None:
            if esperada.get("desfecho") != "nao_recolher" or processos:
                c.detalhes.append(f"retenção {codigo} não foi registrada")
                _piorar(c, "DIVERGE")
            continue
        if _decimal(r.valor) != _decimal(esperada["valor"]):
            c.detalhes.append(f"retenção {codigo}: valor esperado {esperada['valor']}, obtido {r.valor}")
            _piorar(c, "DIVERGE")
        if esperada.get("base") and _decimal(r.rendimento_tributavel) != _decimal(esperada["base"]):
            c.detalhes.append(f"retenção {codigo}: base esperada {esperada['base']}, obtida {r.rendimento_tributavel}")
            _piorar(c, "DIVERGE")
        if esperada.get("competencia") and _competencia(r.competencia) != _competencia(esperada["competencia"]):
            c.detalhes.append(f"retenção {codigo}: competência esperada {_competencia(esperada['competencia'])}, "
                              f"obtida {_competencia(r.competencia) or 'nenhuma'}")
            _piorar(c, "DIVERGE")
        if esperada.get("desfecho") == "recolhida" and not r.estado_def.final:
            motivo = ctx.retencoes_recusadas.get(r.pk, "")
            c.detalhes.append(f"retenção {codigo} {_competencia(r.competencia)} ficou {r.rotulo_estado}"
                              + (f" (agrupamento recusado: {motivo[:200]})" if motivo else ""))
            _piorar(c, "TRAVADO")
        if esperada.get("desfecho") == "nao_recolher" and r.processo_pagamento_id:
            c.detalhes.append(f"retenção {codigo} da nota cancelada foi para o recolhimento "
                              f"#{r.processo_pagamento_id} ({r.rotulo_estado})")
            resultados["D20"] = (f"PASSOU: retenção {codigo} de processo não pago agrupada no recolhimento "
                                 f"#{r.processo_pagamento_id} e ficou {r.rotulo_estado}")
    if "D20" in (gabarito.get("defeitos") or []) and "D20" not in resultados:
        resultados["D20"] = "barrado: nenhuma retenção da nota cancelada foi para recolhimento"
    for codigo in gabarito.get("sem_retencao_de") or []:
        if any(x.codigo.codigo == str(codigo) for x in retencoes):
            c.detalhes.append(f"retenção {codigo} registrada, mas a nota não a destaca")
            _piorar(c, "DIVERGE")

    if "D21" in (gabarito.get("defeitos") or []):
        tardias = [r for r in retencoes if r.pk in ctx.retencoes_recusadas]
        if tardias:
            resultados["D21"] = ("parado: o GeCap recusou incluir " + ", ".join(
                f"{r.codigo.codigo} {_competencia(r.competencia)}" for r in tardias)
                + f" no recolhimento já enviado ({ctx.retencoes_recusadas[tardias[0].pk][:160]}); "
                "a tela não oferece guia complementar")
        else:
            resultados["D21"] = "as retenções tardias entraram num recolhimento (ver tabela de recolhimentos)"
    if "D22" in (gabarito.get("defeitos") or []):
        atrasos = [a for a in ctx.achados if a["tipo"] == "recolhimento_em_atraso"
                   and caso.id in ctx.casos_do_recolhimento.get(int(a["ref"].split(":")[1]), set())]
        sem_aviso = [a for a in atrasos if "NÃO avisou" in a["descricao"]]
        if not atrasos:
            resultados["D22"] = "nenhum recolhimento do caso saiu depois do prazo legal"
        elif sem_aviso:
            resultados["D22"] = (f"PASSOU: {len(sem_aviso)} guia(s) emitida(s) depois do prazo legal sem aviso do "
                                 "sistema")
        else:
            resultados["D22"] = (f"avisado: {len(atrasos)} guia(s) depois do prazo legal; o painel mostrou o prazo "
                                 "vencido e a guia saiu com multa e juros")

    # EFD-Reinf: o lote da competência traz o evento para o CNPJ do credor?
    credor = processos[0].credor if processos else None
    cnpj = "".join(ch for ch in (getattr(credor, "cpf_cnpj", "") or "") if ch.isdigit())
    for esperado in gabarito.get("reinf_esperada") or []:
        comp = _competencia(esperado["competencia"])
        lote = ctx.lotes_reinf.get(comp)
        evento = esperado["evento"].replace("-", "")
        if lote is None:
            c.detalhes.append(f"{esperado['evento']} {comp}: lote da EFD-Reinf não foi gerado")
            _piorar(c, "TRAVADO")
            continue
        arquivo = next((n for n in lote["xmls"] if f"{evento}_CNPJ_{cnpj}" in n), None)
        if arquivo is None:
            c.detalhes.append(f"{esperado['evento']} {comp}: o lote não traz evento para o CNPJ {cnpj}")
            _piorar(c, "DIVERGE")
            continue
        xml = lote["xmls"][arquivo]
        if evento == "R2010":
            notas = {r.nota_fiscal.numero_nota_fiscal for r in retencoes
                     if r.codigo.serie_reinf == "S2000" and _competencia(r.competencia) == comp}
            faltam = [n for n in notas if f"<nrNF>{n}</nrNF>" not in xml]
            if faltam:
                c.detalhes.append(f"R-2010 {comp}: NF {', '.join(faltam)} fora do evento")
                _piorar(c, "DIVERGE")
        if esperado.get("natureza") and f"<natRend>{esperado['natureza']}</natRend>" not in xml:
            achada = xml.partition("<natRend>")[2].partition("</natRend>")[0]
            c.detalhes.append(f"R-4020 {comp}: natureza esperada {esperado['natureza']}, o lote traz {achada}")
            _piorar(c, "DIVERGE")
    return resultados


def resumo_dos_recolhimentos(rodada: Rodada) -> list[dict]:
    """Linha por recolhimento (código × competência): processo, estado, valor, guia, prazo e casos."""
    from .politicas_retencoes import prazo_do_recolhimento

    ctx = rodada.contexto
    linhas = []
    for rec in DocumentoPagamentoImposto.objects.select_related("codigo_imposto", "processo_recolhimento",
                                                                "processo_recolhimento__subtipo_pagamento"
                                                                ).order_by("competencia", "codigo_imposto__codigo"):
        p = rec.processo_recolhimento
        prazo = prazo_do_recolhimento(ctx, rec.codigo_imposto.codigo, rec.competencia)
        pago = p.data_pagamento if p else None
        if isinstance(pago, str):
            import datetime as dt

            pago = dt.date.fromisoformat(pago[:10])
        linhas.append({
            "codigo": rec.codigo_imposto.codigo, "competencia": _competencia(rec.competencia),
            "processo": p.pk if p else None, "estado": p.rotulo_estado if p else "", "valor": str(p.valor_liquido if p else ""),
            "subtipo": str(p.subtipo_pagamento) if p and p.subtipo_pagamento_id else "",
            "vencimento_no_gecap": str(p.data_vencimento) if p and p.data_vencimento else "",
            "guia": bool(rec.guia_id), "comprovante": bool(rec.comprovante_confirmado_em),
            "pago_em": str(pago or ""), "prazo": str(prazo or ""),
            "em_dia": (pago <= prazo) if (pago and prazo) else None,
            "retencoes": [f"{r.pk}:{r.rotulo_estado}" for r in p.impostos_recolhidos.all()] if p else [],
            "casos": sorted(ctx.casos_do_recolhimento.get(p.pk, set())) if p else [],
        })
    return linhas
