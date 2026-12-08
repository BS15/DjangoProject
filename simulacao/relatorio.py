"""Relatório da rodada: relatorio.md (para ler), resumo.json (para comparar rodadas) e trace.jsonl."""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path

from .corretor import Correcao
from .mesa import Rodada, gravar_trace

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
    achados = achados_da_rodada(rodada)
    situacoes = Counter(c.situacao for c in correcoes)
    falhas = [r for r in rodada.registros if not r.ok]

    resumo = {
        "casos": [c.caso for c in correcoes], "dias_uteis": len(rodada.dias),
        "periodo": [str(rodada.dias[0]), str(rodada.dias[-1])] if rodada.dias else [],
        "motivo_parada": rodada.motivo_parada, "acoes": len(rodada.registros), "acoes_falhas": len(falhas),
        "situacoes": dict(situacoes), "achados_por_tipo": dict(Counter(a["tipo"] for a in achados)),
        "correcoes": [c.__dict__ for c in correcoes], "achados": achados, "diagnosticos": rodada.diagnosticos,
    }
    (saida / "resumo.json").write_text(json.dumps(resumo, ensure_ascii=False, indent=2, default=str), encoding="utf-8")

    L = []
    L.append("# Relatório da simulação dos setores (Fase 0, políticas determinísticas)\n")
    L.append(f"- **Casos:** {', '.join(c.caso for c in correcoes)}")
    if rodada.dias:
        L.append(f"- **Período simulado:** {rodada.dias[0]:%d/%m/%Y} a {rodada.dias[-1]:%d/%m/%Y} "
                 f"({len(rodada.dias)} dias úteis)")
    L.append(f"- **Parada:** {rodada.motivo_parada}")
    L.append(f"- **Ações executadas:** {len(rodada.registros)} ({len(falhas)} recusadas ou com falha)")
    L.append("- **Resultado:** " + ", ".join(f"{ROTULO_SITUACAO[s]}: {n}" for s, n in situacoes.items()))
    L.append("- **Custo de API:** zero (sem IA nesta fase)\n")
    L.append("> Fase 0: cada setor faz o óbvio, sem procurar problemas. Um defeito que \"passou\" aqui é um "
             "defeito que o GeCap não barra sozinho; nas fases com IA, os agentes podem notá-lo.\n")

    L.append("## 1. Resultado por caso\n")
    L.append("| Caso | Situação | Estado final | Observações |")
    L.append("|---|---|---|---|")
    for c in correcoes:
        obs = "; ".join(c.detalhes) or "—"
        L.append(f"| {c.caso} {c.titulo} | {ROTULO_SITUACAO[c.situacao]} | {c.estado or '—'} | {obs} |")

    defeitos = [(c, d) for c in correcoes for d in c.defeitos]
    if defeitos:
        L.append("\n## 2. Defeitos plantados: o sistema barrou?\n")
        L.append("| Caso | Defeito | Expectativa | Resultado |")
        L.append("|---|---|---|---|")
        for c, d in defeitos:
            L.append(f"| {c.caso} | {d['id']} {d['descricao']} | {d['bloqueio_no_sistema']} | {d['resultado']} |")
        L.append("\n*Expectativa: `sim` = o sistema deveria barrar; `desejavel` = aviso útil, não essencial; `julgamento` = cabe a uma pessoa decidir; "
                 "`a_decidir` = regra ainda não definida.*")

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

    L.append("## 6. Como conferir no GeCap\n")
    if banco_mantido:
        L.append(f"O banco foi mantido. Entre no GeCap de desenvolvimento com qualquer persona do acervo "
                 f"(usuário = chave em `mundo/pessoas.yaml`, ex.: `elisa_souza`, `diego_farias`; senha `{senha}`) "
                 "e abra as filas de cada setor. O histórico de cada processo mostra quem fez cada transição.")
    else:
        L.append("A rodada foi desfeita no fim (banco intacto). Para navegar no resultado, rode de novo com "
                 "`--manter-banco` num banco de desenvolvimento descartável.")
    L.append("\nArquivos desta rodada: `relatorio.md`, `resumo.json` (para comparar rodadas) e `trace.jsonl` "
             "(cada ação, com a resposta da tela).")
    caminho = saida / "relatorio.md"
    caminho.write_text("\n".join(L) + "\n", encoding="utf-8")
    return caminho
