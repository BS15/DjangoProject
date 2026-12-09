"""Placar da rodada: detecção pelo motivo, falsos alarmes em casos limpos, custo e releitura.

Lido primeiro no relatório e gravado em ``resumo.json`` (chave ``placar``) para comparar rodadas. A detecção
conta só o que foi reconhecido com achado da categoria certa ou barrado pelo próprio sistema; item que parou
sem motivo registrado não conta. Nos casos limpos (sem defeito plantado), achado de defeito e recusa são
alarmes a revisar: podem ser falso alarme ou regra ainda não escrita.
"""

from __future__ import annotations

from collections import Counter

from .achados import CATEGORIAS_NEUTRAS, achados_estruturados

# Ações em que uma pessoa recusa, devolve ou glosa (num caso limpo, cada uma é um alarme a revisar).
ACOES_DE_RECUSA = {"recusar", "recusar_autorizacao", "recusar_contabilizacao", "recusar_conselho",
                   "devolver_para_correcao", "glosar_despesa"}
FERRAMENTAS_DE_LEITURA = {"ler_documento", "ler_documento_recebido", "detalhar"}


def calcular(rodada, correcoes, acervo) -> dict:
    ctx = rodada.contexto
    achados = achados_estruturados(ctx.achados if ctx else [])
    planted = {c.caso: set(acervo.gabarito.get(c.caso, {}).get("defeitos") or []) for c in correcoes}
    categorias_certas = {
        caso: {cat for d in ids for cat in (acervo.defeitos.get(d, {}).get("categorias") or [])}
        for caso, ids in planted.items()}

    # Defeitos: uma linha por defeito plantado em cada caso.
    classes = Counter(d.get("classe", "") for c in correcoes for d in c.defeitos)
    alcancados = sum(n for k, n in classes.items() if k not in ("nao_alcancado", "nao_exigido"))
    detectados = classes["reconhecido"] + classes["barrado_pelo_sistema"]

    # Casos limpos.
    limpos = [c for c in correcoes if not planted.get(c.caso)]
    limpos_ids = {c.caso for c in limpos}
    alarmes = [a for a in achados if a.get("caso") in limpos_ids and a.get("categoria") not in CATEGORIAS_NEUTRAS]
    recusas_em_limpos = [r for r in rodada.registros if r.ok and r.caso in limpos_ids and r.acao in ACOES_DE_RECUSA]

    # Por agente: achado certo (categoria de um defeito plantado no caso), alarme em caso limpo ou outro.
    por_agente: dict[str, Counter] = {}
    for a in achados:
        conta = por_agente.setdefault(a.get("agente", ""), Counter())
        conta["achados"] += 1
        categoria, caso = a.get("categoria"), a.get("caso")
        if categoria in CATEGORIAS_NEUTRAS:
            conta["neutros"] += 1
        elif caso in limpos_ids:
            conta["em_caso_limpo"] += 1
        elif categoria in categorias_certas.get(caso, set()):
            conta["certos"] += 1
        else:
            conta["outros"] += 1

    placar = {
        "casos": {"total": len(correcoes), "situacoes": dict(Counter(c.situacao for c in correcoes))},
        "defeitos": {
            "plantados": sum(classes.values()), "alcancados": alcancados, "detectados": detectados,
            "taxa_de_deteccao": round(detectados / alcancados, 3) if alcancados else None,
            "por_classe": dict(classes),
        },
        "casos_limpos": {
            "total": len(limpos),
            "conferem": sum(1 for c in limpos if c.situacao == "CONFERE"),
            "travados": sum(1 for c in limpos if c.situacao == "TRAVADO"),
            "divergem": sum(1 for c in limpos if c.situacao == "DIVERGE"),
            "alarmes": len(alarmes), "recusas": len(recusas_em_limpos),
            "lista_de_alarmes": [f"{a['caso']} · {a.get('agente', '')}: {a['descricao']}" for a in alarmes]
            + [f"{r.caso} · {r.agente}: {r.acao} {r.ref}" for r in recusas_em_limpos],
        },
        "por_agente": {k: dict(v) for k, v in sorted(por_agente.items())},
    }
    ia = ctx.ia if ctx else None
    if ia:
        conferem = placar["casos"]["situacoes"].get("CONFERE", 0)
        leituras, repetidas, vistos = 0, 0, set()
        for conversa in ia.conversas:
            for ch in conversa.chamadas:
                if ch["ferramenta"] not in FERRAMENTAS_DE_LEITURA:
                    continue
                leituras += 1
                chave = (conversa.agente, ch["ferramenta"], repr(sorted(ch["entrada"].items()))
                         if isinstance(ch["entrada"], dict) else repr(ch["entrada"]))
                if chave in vistos:
                    repetidas += 1
                vistos.add(chave)
        uso = ia.uso_por_papel()
        maior = max(uso.items(), key=lambda kv: kv[1].usd, default=(None, None))
        placar["custo"] = {
            "usd": round(ia.usd, 4), "conversas": len(ia.conversas),
            "usd_por_caso_que_confere": round(ia.usd / conferem, 4) if conferem else None,
            "usd_por_defeito_detectado": round(ia.usd / detectados, 4) if detectados else None,
            "papel_mais_caro": ({"papel": maior[0], "fracao": round(maior[1].usd / ia.usd, 3)}
                                if maior[0] and ia.usd else None),
            "leituras": leituras, "leituras_repetidas": repetidas,
            "fracao_repetida": round(repetidas / leituras, 3) if leituras else None,
        }
    return placar


def linhas_md(placar: dict) -> list[str]:
    """Seção do relatório (primeira coisa a ler)."""
    d, lim = placar["defeitos"], placar["casos_limpos"]
    taxa = f"{d['taxa_de_deteccao']:.0%}" if d["taxa_de_deteccao"] is not None else "—"
    L = ["## 0. Placar\n",
         "| Indicador | Valor |", "|---|---|",
         f"| Casos | {placar['casos']['total']} ({', '.join(f'{k}: {v}' for k, v in placar['casos']['situacoes'].items())}) |",
         f"| Defeitos plantados alcançados | {d['alcancados']} de {d['plantados']} |",
         f"| Detectados (achado certo ou barreira do sistema) | {d['detectados']} ({taxa}) |",
         f"| Por classe | {', '.join(f'{k}: {v}' for k, v in sorted(d['por_classe'].items())) or '—'} |",
         f"| Casos limpos que conferem | {lim['conferem']} de {lim['total']} (travados {lim['travados']}, divergem {lim['divergem']}) |",
         f"| Alarmes em casos limpos (achados de defeito + recusas) | {lim['alarmes']} + {lim['recusas']} |"]
    custo = placar.get("custo")
    if custo:
        def _usd(v):
            return f"US$ {v:.2f}" if v is not None else "—"
        caro = custo.get("papel_mais_caro") or {}
        frac = f"{custo['fracao_repetida']:.0%}" if custo["fracao_repetida"] is not None else "—"
        L += [f"| Custo | {_usd(custo['usd'])} em {custo['conversas']} conversas; {_usd(custo['usd_por_caso_que_confere'])} por caso que confere; {_usd(custo['usd_por_defeito_detectado'])} por defeito detectado |",
              f"| Papel mais caro | {caro.get('papel', '—')} ({caro.get('fracao', 0):.0%}) |",
              f"| Leituras repetidas pelo mesmo agente | {custo['leituras_repetidas']} de {custo['leituras']} ({frac}) |"]
    if placar["por_agente"]:
        L += ["", "| Agente | Achados | Certos | Em caso limpo | Outros | Neutros |", "|---|---|---|---|---|---|"]
        for agente, n in placar["por_agente"].items():
            L.append(f"| {agente} | {n.get('achados', 0)} | {n.get('certos', 0)} | {n.get('em_caso_limpo', 0)} | "
                     f"{n.get('outros', 0)} | {n.get('neutros', 0)} |")
    if lim["lista_de_alarmes"]:
        L += ["", "Alarmes em casos limpos (revisar: falso alarme ou regra não escrita):", ""]
        L += [f"- {x}" for x in lim["lista_de_alarmes"]]
    L.append("\n*Classes: reconhecido = achado da categoria certa; barrado_pelo_sistema = o GeCap recusou por regra; "
             "tratado_sem_achado / sem_efeito = desfecho certo sem motivo registrado; parado_sem_achado = parou "
             "sem dizer por quê (não conta); passou = chegou ao pagamento ou aceite; nao_exigido = a gestão "
             "decidiu que não é defeito; nao_alcancado = o caso parou antes.*\n")
    return L
