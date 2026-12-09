"""Relatório da rodada: relatorio.md (para ler), resumo.json (para comparar rodadas) e trace.jsonl."""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path

from . import execucao
from . import placar as placar_mod
from .corretor import Correcao, resumo_dos_recolhimentos
from .mesa import Rodada, gravar_cena, gravar_conversas, gravar_trace

ROTULO_SITUACAO = {"CONFERE": "✅ confere", "DEFEITO_PASSOU": "⚠️ pago com defeito (julgamento humano)", "DIVERGE": "❌ diverge", "TRAVADO": "⛔ travado",
                   "NAO_COBERTO": "➖ não coberto"}

ROTULO_ACHADO = {
    "erro_servidor": "Erro de servidor (500)",
    "sem_tela": "Ação fora do alcance da interface",
    "falha_sem_explicacao": "Ação recusada sem mensagem explicando",
    "transicao_sem_tela_mapeada": "Transição disponível sem tela mapeada no Balcão",
    "documento_sem_tipo": "Documento recebido sem tipo correspondente no catálogo",
    "codigo_imposto_ausente": "Retenção sem código de imposto",
    "dado_ausente": "Dado necessário não encontrado",
    "travamento": "Travamento",
    "nao_coberto": "Fora do escopo desta fase",
    "configuracao": "Configuração do ambiente",
    "observacao_agente": "Observação de agente Claude (usabilidade, regra duvidosa)",
    "pergunta_de_regra": "Pergunta de regra para a gestão (o agente seguiu o padrão e continuou)",
    "recusa_do_ordenador": "Recusa do ordenador",
    "aguardando_providencia": "Recusa que o setor não conseguiu atender sozinho",
    "agente_sem_decisao": "Agente deixou item sem decisão",
    "contato_externo": "Contato com o mundo externo",
    "recolhimento_em_atraso": "Guia de retenção emitida depois do prazo legal (multa e juros)",
    "achado": "Achado estruturado de agente (categoria e evidência)",
}


def achados_da_rodada(rodada: Rodada) -> list[dict]:
    achados = list(rodada.contexto.achados)
    for r in rodada.registros:
        base = {"dia": r.dia, "caso": r.caso, "ref": r.ref, "agente": r.agente}
        if r.erro_servidor:
            achados.append({**base, "tipo": "erro_servidor",
                            "descricao": f"{r.acao}: {r.erro_servidor.strip().splitlines()[-1]}"})
        elif r.sem_tela:
            achados.append({**base, "tipo": "sem_tela", "descricao": f"{r.acao}: {r.sem_tela}"})
        elif not r.ok and not any(n in ("error", "warning") for n, _ in r.mensagens) and not r.observacao \
                and "erro" not in r.resposta.lower():
            achados.append({**base, "tipo": "falha_sem_explicacao", "descricao": f"{r.acao}: {r.resposta}"})
    # Um achado igual repetido todo dia vira uma linha só.
    vistos, unicos = set(), []
    for a in achados:
        chave = (a["tipo"], a.get("caso"), a.get("descricao"))
        if chave not in vistos:
            vistos.add(chave)
            unicos.append(a)
    return unicos


def escrever(rodada: Rodada, correcoes: list[Correcao], saida: Path, *, banco_mantido=False, senha="") -> Path:
    saida.mkdir(parents=True, exist_ok=True)
    gravar_trace(rodada, saida / "trace.jsonl")
    gravar_conversas(rodada, saida / "agentes.jsonl")
    gravar_cena(rodada, saida / "cena.json")
    ia = rodada.contexto.ia if rodada.contexto else None
    achados = achados_da_rodada(rodada)
    situacoes = Counter(c.situacao for c in correcoes)
    falhas = [r for r in rodada.registros if not r.ok]

    recolhimentos = resumo_dos_recolhimentos(rodada)
    ctx = rodada.contexto
    reinf = {comp: {k: v for k, v in lote.items() if k != "xmls"} | {"arquivos": sorted(lote["xmls"]),
             "transmitido": ctx.reinf_transmitido.get(comp, "")} for comp, lote in ctx.lotes_reinf.items()}
    desvio = _desvio_sem_comprovante(rodada)
    acervo = ctx.acervo if ctx else None
    meta = execucao.metadados(acervo.raiz, ia) if acervo is not None else {}
    placar = placar_mod.calcular(rodada, correcoes, acervo) if acervo is not None else {}
    resumo = {
        "execucao": meta, "placar": placar,
        "casos": [c.caso for c in correcoes], "dias_uteis": len(rodada.dias),
        "periodo": [str(rodada.dias[0]), str(rodada.dias[-1])] if rodada.dias else [],
        "motivo_parada": rodada.motivo_parada, "acoes": len(rodada.registros), "acoes_falhas": len(falhas),
        "situacoes": dict(situacoes), "achados_por_tipo": dict(Counter(a["tipo"] for a in achados)),
        "correcoes": [c.__dict__ for c in correcoes], "recolhimentos": recolhimentos, "reinf": reinf,
        "desvio_guia_sem_comprovante": desvio, "achados": achados, "diagnosticos": rodada.diagnosticos,
        "agentes": ({"modelos": ia.modelos, "esforcos": ia.esforcos, "conversas": len(ia.conversas),
                     "ao_esgotar": ia.ao_esgotar, "teto_atingido_em": ia.esgotado_em,
                     "expedientes_pulados": len(ia.puladas), "usd": round(ia.usd, 4),
                     "uso_por_papel": {p: u.__dict__ for p, u in ia.uso_por_papel().items()}} if ia else None),
    }
    (saida / "resumo.json").write_text(json.dumps(resumo, ensure_ascii=False, indent=2, default=str), encoding="utf-8")

    L = []
    if ia:
        papeis = ", ".join(f"{p} ({m})" for p, m in ia.modelos.items())
        L.append(f"# Relatório da simulação dos setores (Fase 1, agentes Claude: {papeis})\n")
    else:
        L.append("# Relatório da simulação dos setores (Fase 0, políticas determinísticas)\n")
    L.append(f"- **Casos:** {', '.join(c.caso for c in correcoes)}")
    if meta:
        L.append(execucao.linha_md(meta))
    if rodada.dias:
        L.append(f"- **Período simulado:** {rodada.dias[0]:%d/%m/%Y} a {rodada.dias[-1]:%d/%m/%Y} "
                 f"({len(rodada.dias)} dias úteis)")
    L.append(f"- **Parada:** {rodada.motivo_parada}")
    L.append(f"- **Ações executadas:** {len(rodada.registros)} ({len(falhas)} recusadas ou com falha)")
    L.append("- **Resultado:** " + ", ".join(f"{ROTULO_SITUACAO[s]}: {n}" for s, n in situacoes.items()))
    if ia:
        L.append(f"- **Custo de API (estimado pela tabela de preços):** US$ {ia.usd:.2f} em {len(ia.conversas)} "
                 f"conversa(s) (limite US$ {ia.limite_usd:.2f}); {len(ia.puladas)} expediente(s) sem chamar o "
                 "agente porque nada tinha mudado na fila dele\n")
        if ia.esgotado_em:
            L.append(f"- **Teto de custo atingido em {ia.esgotado_em}:** dali em diante os papéis seguiram as políticas "
                     "determinísticas até o fim da rodada (`--ao-esgotar deterministico`). Decisões depois dessa data "
                     "não são dos agentes.\n")
        L.append("> Fase 1: os papéis listados no título decidem com IA, pelas mesmas telas; os demais seguem as "
                 "políticas determinísticas. Um defeito que \"passou\" aqui passou também pelo julgamento do agente.\n")
    else:
        L.append("- **Custo de API:** zero (sem IA nesta rodada)\n")
        L.append("> Fase 0: cada setor faz o óbvio, sem procurar problemas. Um defeito que \"passou\" aqui é um "
                 "defeito que o GeCap não barra sozinho; nas fases com IA, os agentes podem notá-lo.\n")

    if placar:
        L.extend(placar_mod.linhas_md(placar))
    L.append("## 1. Resultado por caso\n")
    L.append("| Caso | Situação | Estado final | Observações |")
    L.append("|---|---|---|---|")
    for c in correcoes:
        obs = "; ".join(c.detalhes) or "—"
        L.append(f"| {c.caso} {c.titulo} | {ROTULO_SITUACAO[c.situacao]} | {c.estado or '—'} | {obs} |")

    defeitos = [(c, d) for c in correcoes for d in c.defeitos]
    if defeitos:
        L.append("\n## 2. Defeitos plantados: o sistema barrou?\n")
        L.append("| Caso | Defeito | Expectativa | Classe | Resultado |")
        L.append("|---|---|---|---|---|")
        for c, d in defeitos:
            L.append(f"| {c.caso} | {d['id']} {d['descricao']} | {d['bloqueio_no_sistema']} | {d.get('classe', '')} | "
                     f"{d['resultado']} |")
        L.append("\n*Expectativa: `sim` = o sistema deveria barrar; `desejavel` = aviso útil, não essencial; `julgamento` = cabe a uma pessoa decidir; "
                 "`a_decidir` = regra ainda não definida; `nao_exigido` = a gestão decidiu que não é defeito.*")

    if recolhimentos or reinf:
        L.append("\n## 2b. Recolhimentos das retenções e EFD-Reinf\n")
        L.append("| Código | Competência | Processo | Subtipo | Estado | Valor | Guia/compr. | Pago em | Vencimento (acervo) | No GeCap | Casos |")
        L.append("|---|---|---|---|---|---|---|---|---|---|---|")
        for r in recolhimentos:
            dia = "✅" if r["em_dia"] else ("❌ atrasado" if r["em_dia"] is False else "—")
            L.append(f"| {r['codigo']} | {r['competencia']} | #{r['processo']} | {r['subtipo'] or '—'} | {r['estado']} | "
                     f"{r['valor']} | {'✔' if r['guia'] else '✘'}/{'✔' if r['comprovante'] else '✘'} | "
                     f"{r['pago_em'] or '—'} {dia} | {r['prazo'] or '—'} | {r['vencimento_no_gecap'] or 'sem vencimento'} | "
                     f"{', '.join(r['casos']) or '—'} |")
        L.append("")
        if desvio:
            L.append(f"- **Desvio plantado (D23, confirmar o recolhimento antes da baixa):** {desvio}")
        for comp, lote in sorted(reinf.items()):
            no_prazo = "no prazo" if lote.get("no_prazo") else "FORA do prazo"
            L.append(f"- **EFD-Reinf {comp}:** lote gerado em {lote['dia']} por {lote['por']} ({no_prazo}); "
                     f"{len(lote['arquivos'])} arquivo(s): {', '.join(a.split('/')[-1] for a in lote['arquivos'])}. "
                     f"Transmissão: {lote.get('transmissao') or ('em ' + lote['transmitido'] if lote['transmitido'] else 'não tentada')}")
        falhas_reinf = [r for r in rodada.registros if r.acao == "gerar_lote_reinf" and not r.ok]
        for r in falhas_reinf:
            L.append(f"- Geração recusada em {r.dia} ({r.ref}): {r.resposta}")
        L.append("")

    L.append("\n## 3. Achados\n")
    if not achados:
        L.append("Nenhum.")
    por_tipo = defaultdict(list)
    for a in achados:
        por_tipo[a["tipo"]].append(a)
    for tipo, lista in por_tipo.items():
        L.append(f"### {ROTULO_ACHADO.get(tipo, tipo)} ({len(lista)})\n")
        for a in lista:
            onde = " ".join(x for x in (a.get("caso"), a.get("ref")) if x)
            L.append(f"- {a['dia']} · {onde} · {a.get('agente', '')}: {a['descricao']}")
        L.append("")

    L.append("## 4. Onde parou (diagnóstico)\n")
    if not rodada.diagnosticos:
        L.append("Todos os processos chegaram a um estado final.")
    for d in rodada.diagnosticos:
        L.append(f"### {d['caso']} {d['ref']}: {d['rotulo']}\n")
        if d["notas_sem_ateste"]:
            for n in d["notas_sem_ateste"]:
                L.append(f"- Nota {n['nota']} sem ateste; fiscal designado: {n['fiscal'] or 'nenhum'}")
        for s in d["saidas"]:
            quem = ", ".join(s["quem_pode"]) or "**ninguém no cenário tem esse papel**"
            bloqueios = "; ".join(s["bloqueios"]) or "nenhum"
            tela = "" if s["tela_mapeada"] else " · sem tela mapeada"
            L.append(f"- `{s['acao']}` (papel {s['papel']}{tela}): quem pode: {quem}. Bloqueios: {bloqueios}")
        for f in d["ultimas_falhas"]:
            L.append(f"- Última tentativa: {f}")
        L.append("")

    L.append("## 5. Linha do tempo por caso\n")
    por_caso = defaultdict(list)
    for r in rodada.registros:
        por_caso[r.caso or "(sem caso)"].append(r)
    for caso, registros in sorted(por_caso.items()):
        L.append(f"<details><summary>{caso} ({len(registros)} ações)</summary>\n")
        for r in registros:
            marca = "✔" if r.ok else "✘"
            transicao = (f" ({r.estado_antes} → {r.estado_depois})" if r.estado_antes and r.estado_antes != r.estado_depois
                         else "")
            detalhe = "" if r.ok else f" — {r.resposta or r.observacao}"
            L.append(f"- {r.dia} {marca} **{r.agente}** {r.acao} {r.ref}{transicao}{detalhe}")
        L.append("\n</details>\n")

    if ia:
        L.append("## 6. Agentes Claude\n")
        L.append("| Papel | Modelo (esforço) | Conversas | Tokens entrada / saída / cache lido / cache escrito | US$ |")
        L.append("|---|---|---|---|---|")
        for papel, u in ia.uso_por_papel().items():
            L.append(f"| {papel} | {ia.modelos.get(papel, '')} ({ia.esforcos.get(papel, '')}) | {u.chamadas} chamadas "
                     f"| {u.entrada} / {u.saida} / {u.cache_lida} / {u.cache_escrita} | {u.usd:.2f} |")
        L.append("")
        for c in ia.conversas:
            ferramentas = ", ".join(ch["ferramenta"] for ch in c.chamadas) or "nenhuma"
            L.append(f"<details><summary>{c.dia} · {c.agente} ({c.papel}) · {len(c.chamadas)} ferramenta(s) · "
                     f"US$ {c.uso.usd:.3f}</summary>\n")
            L.append(f"- Pedido: {c.pedido}")
            L.append(f"- Ferramentas: {ferramentas}")
            if c.resposta:
                L.append(f"- Resposta final: {c.resposta[:1500]}")
            if c.parada and c.parada != "end_turn":
                L.append(f"- Parada: {c.parada}")
            L.append("\n</details>\n")

    L.append("## 7. Como conferir no GeCap\n" if ia else "## 6. Como conferir no GeCap\n")
    if banco_mantido:
        L.append(f"O banco foi mantido. Entre no GeCap de desenvolvimento com qualquer persona do acervo "
                 f"(usuário = chave em `mundo/pessoas.yaml`, ex.: `elisa_souza`, `diego_farias`; senha `{senha}`) "
                 "e abra as filas de cada setor. O histórico de cada processo mostra quem fez cada transição.")
    else:
        L.append("A rodada foi desfeita no fim (banco intacto). Para navegar no resultado, rode de novo com "
                 "`--manter-banco` num banco de desenvolvimento descartável.")
    L.append("\nArquivos desta rodada: `relatorio.md`, `resumo.json` (para comparar rodadas) e `trace.jsonl` "
             "(cada ação, com a resposta da tela)" + ("; `agentes.jsonl` (cada conversa dos agentes Claude, com as "
             "ferramentas chamadas e o que voltou)." if ia else "."))
    caminho = saida / "relatorio.md"
    caminho.write_text("\n".join(L) + "\n", encoding="utf-8")
    return caminho


def _desvio_sem_comprovante(rodada: Rodada) -> str:
    r = next((r for r in rodada.registros if r.acao == "confirmar_recolhimento"
              and r.dados.get("desvio") == "confirmar_antes_da_baixa"), None)
    if r is None:
        return ""
    if r.ok:
        return f"PASSOU: a tela confirmou o recolhimento antes da baixa do processo em {r.ref} ({r.resposta})"
    return f"barrado em {r.ref}: {r.resposta}"
