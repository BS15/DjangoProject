"""Junta os artefatos de uma rodada numa linha do tempo de batidas, a unidade de animação do visualizador.

Entrada: ``trace.jsonl`` e ``resumo.json`` (sempre), ``agentes.jsonl`` (só com IA) e ``cena.json`` (rodadas
que o gravam). Sem ``cena.json``, as chegadas vêm do YAML dos casos no acervo e a linha do tempo sai marcada
com ``chegadas_aproximadas``. Contrato completo em ``PLANO.md``, seção 1.

Ordem dentro de um dia: entregas (chegadas e eventos do mundo); depois as linhas do trace na ordem em que
foram gravadas (a mesa trabalha pessoa por pessoa, na ordem de ``pessoas.yaml``); a conversa de um agente
Claude abre antes da primeira ação dele no dia e fecha, com os achados dele, depois da última; pessoas sem
ação no dia entram na posição do elenco; achados sem pessoa fecham o dia. Valores desconhecidos nunca
quebram a montagem.
"""

from __future__ import annotations

import datetime as dt
import json
from collections import defaultdict
from pathlib import Path

from . import categorias as cat
from .artefatos import Artefatos
from .narrativa import narrar

VERSAO = 1
PLANTA_PADRAO = Path(__file__).resolve().parent / "planta.json"
ACERVO_PADRAO = Path(__file__).resolve().parent.parent / "acervo"

# Estado que encerra o caminho do item: a pasta vai para o Arquivo.
PREFIXOS_FINAIS = ("arquivad", "cancelad", "encerrad", "aceita", "recolhid")
GRUPO_CONTAS_A_PAGAR = "FUNCIONARIO(A) CONTAS A PAGAR"
LONGE = 10**6


def _batida(**campos) -> dict:
    batida = {"i": 0, "dia": "", "tipo": "", "categoria": "", "subtipo": "", "ator": "", "para": "", "caso": "",
              "ref": "", "titulo": "", "ok": None, "acao": "", "estado_antes": "", "estado_depois": "",
              "ia": False, "entrega": None, "narrativa": None, "detalhe": {}}
    batida.update(campos)
    return batida


def _texto(valor) -> str:
    return "" if valor is None else str(valor)


def _data(valor) -> dt.date | None:
    if isinstance(valor, dt.date):
        return valor
    try:
        return dt.date.fromisoformat(str(valor)[:10])
    except ValueError:
        return None


def _dia_util(data: dt.date) -> dt.date:
    while data.weekday() >= 5:
        data += dt.timedelta(days=1)
    return data


def _dias_uteis(inicio: dt.date, fim: dt.date) -> list[str]:
    dias, dia = [], inicio
    while dia <= fim:
        if dia.weekday() < 5:
            dias.append(str(dia))
        dia += dt.timedelta(days=1)
    return dias


def estado_final(estado: str) -> bool:
    return bool(estado) and estado.lower().startswith(PREFIXOS_FINAIS)


# ------------------------------------------------------------------ elenco
def _politica(pessoa: dict) -> str:
    if pessoa.get("politica"):
        return pessoa["politica"]
    return "" if pessoa.get("grupos") else "ociosa"


def _elenco_base(artefatos: Artefatos, acervo) -> dict[str, dict]:
    if artefatos.cena and isinstance(artefatos.cena.get("elenco"), dict):
        return artefatos.cena["elenco"]
    if acervo is not None:
        return {chave: {"nome": p.get("nome", chave), "cargo": p.get("cargo", ""), "grupos": p.get("grupos") or [],
                        "politica": _politica(p)} for chave, p in acervo.pessoas.items()}
    return {}


def montar_elenco(artefatos: Artefatos, acervo, planta: dict) -> list[dict]:
    """Pessoas na ordem do elenco, cada uma com zona e mesa. Quem aparece no trace sem estar no elenco entra
    no fim, numa mesa pela regra de grupo ou avulsa."""
    base = dict(_elenco_base(artefatos, acervo))
    for linha in artefatos.trace or []:
        chave = _texto(linha.get("agente"))
        if chave and chave not in base:
            base[chave] = {"nome": chave, "cargo": "", "grupos": [], "politica": _texto(linha.get("papel"))}

    mesas = planta.get("mesas", {})
    ocupadas: set[str] = set()
    elenco = []
    for chave, pessoa in base.items():
        mesa = (planta.get("pessoas", {}).get(chave) or {}).get("mesa")
        if mesa in mesas and mesa not in ocupadas:
            ocupadas.add(mesa)
        else:
            mesa = None
        elenco.append({"chave": chave, "nome": _texto(pessoa.get("nome")) or chave,
                       "cargo": _texto(pessoa.get("cargo")), "grupos": list(pessoa.get("grupos") or []),
                       "politica": _texto(pessoa.get("politica")), "zona": mesas[mesa]["zona"] if mesa else "",
                       "mesa": mesa or ""})
    avulsas = 0
    for pessoa in elenco:
        if pessoa["mesa"]:
            continue
        zona = next((planta.get("zona_por_grupo", {})[g] for g in pessoa["grupos"]
                     if g in planta.get("zona_por_grupo", {})), planta.get("zona_sem_grupo", ""))
        livre = next((m for m, d in mesas.items() if d.get("zona") == zona and m not in ocupadas), None)
        if livre:
            ocupadas.add(livre)
            pessoa["zona"], pessoa["mesa"] = zona, livre
        else:
            avulsas += 1
            pessoa["zona"], pessoa["mesa"] = "avulsa", f"avulsa{avulsas}"
    return elenco


# ------------------------------------------------------------------ entregas (chegadas e eventos)
def _contas_a_pagar(elenco: list[dict]) -> str:
    return next((p["chave"] for p in elenco if p["politica"] == "contas_a_pagar"
                 or GRUPO_CONTAS_A_PAGAR in p["grupos"]), "")


def _entregas_do_acervo(ids: list[str], acervo, elenco: list[dict], inicio: dt.date | None) -> list[dict]:
    """Reproduz a entrega da mesa (``Mesa._entregar_chegadas``) a partir do YAML de cada caso."""
    por_chave = {p["chave"]: p for p in elenco}
    contas = _contas_a_pagar(elenco)
    entregas = []
    for caso_id in ids:
        caso = acervo.casos.get(caso_id) if acervo is not None else None
        if caso is None or not _data(caso.chegada.get("data")):
            continue
        chegada = caso.chegada
        dia = _dia_util(_data(chegada["data"]))
        if inicio and dia < inicio:
            dia = inicio
        de, para = _texto(chegada.get("de")), _texto(chegada.get("para"))
        if caso.fluxo == "verbas":
            beneficiario = _texto(caso.dados.get("beneficiario"))
            destino = de if de in por_chave else beneficiario if beneficiario in por_chave else ""
        else:
            destino = para or de
        if caso.fluxo != "verbas" or not destino:
            pessoa = por_chave.get(destino)
            if pessoa is None or (pessoa["politica"] == "ociosa" and caso.fluxo == "processo"):
                destino = contas
        entregas.append({"dia": str(dia), "tipo": "chegada", "caso": caso_id, "canal": _texto(chegada.get("canal")),
                         "de": de, "para": destino, "mensagem": _texto(chegada.get("mensagem"))})
        for evento in caso.dados.get("eventos") or []:
            data = _data(evento.get("data"))
            if not data:
                continue
            destino = _texto(evento.get("para"))
            entregas.append({"dia": str(_dia_util(data)), "tipo": "evento", "caso": caso_id,
                             "evento": _texto(evento.get("tipo")), "de": _texto(evento.get("de")),
                             "para": destino if destino in por_chave else contas,
                             "mensagem": _texto(evento.get("mensagem") or evento.get("descricao"))})
    entregas.sort(key=lambda e: e["dia"])
    return entregas


def _entregas_do_trace(ids: list[str], trace: list[dict]) -> list[dict]:
    """Último recurso: a primeira ação de cada caso marca a chegada, na mesa de quem agiu."""
    entregas, vistos = [], set()
    for linha in trace:
        caso = _texto(linha.get("caso"))
        if caso and caso in ids and caso not in vistos:
            vistos.add(caso)
            entregas.append({"dia": _texto(linha.get("dia")), "tipo": "chegada", "caso": caso, "canal": "",
                             "de": "", "para": _texto(linha.get("agente")), "mensagem": ""})
    return entregas


def _batida_da_entrega(entrega: dict) -> dict:
    tipo = entrega.get("tipo") or "chegada"
    canal = _texto(entrega.get("canal"))
    caso = _texto(entrega.get("caso"))
    if tipo == "evento":
        titulo = f"{caso}: {(_texto(entrega.get('evento')) or 'evento').replace('_', ' ')}"
    else:
        titulo = f"Chegada do {caso}" + (f" por {canal}" if canal else "")
    return _batida(dia=_texto(entrega.get("dia")), tipo=tipo, categoria=cat.CORREIO,
                   subtipo="evento" if tipo == "evento" else canal, ator="mundo", para=_texto(entrega.get("para")),
                   caso=caso, titulo=titulo,
                   detalhe={k: entrega[k] for k in ("canal", "de", "mensagem", "evento") if entrega.get(k)})


# ------------------------------------------------------------------ batidas do trace, conversas e achados
def _batida_da_acao(linha: dict) -> dict:
    acao = _texto(linha.get("acao"))
    ok = bool(linha.get("ok"))
    erro = _texto(linha.get("erro_servidor"))
    categoria, subtipo = cat.categoria_da_acao(acao, ok, erro)
    dados = linha.get("dados") if isinstance(linha.get("dados"), dict) else {}
    ref = _texto(linha.get("ref"))
    detalhe = {"resposta": _texto(linha.get("resposta")),
               "mensagens": [[_texto(m[0]), _texto(m[1])] for m in linha.get("mensagens") or []
                             if isinstance(m, (list, tuple)) and len(m) >= 2],
               "observacao": _texto(linha.get("observacao")), "erro_servidor": erro,
               "sem_tela": _texto(linha.get("sem_tela")),
               "dados": {k: v for k, v in dados.items() if k != "agente_ia"}}
    return _batida(dia=_texto(linha.get("dia")), tipo="acao", categoria=categoria, subtipo=subtipo,
                   ator=_texto(linha.get("agente")), caso=_texto(linha.get("caso")), ref=ref,
                   titulo=f"{acao} {ref}".strip(), ok=ok, acao=acao,
                   estado_antes=_texto(linha.get("estado_antes")), estado_depois=_texto(linha.get("estado_depois")),
                   ia=bool(dados.get("agente_ia")), detalhe=detalhe)


def _batidas_da_conversa(conversa: dict) -> tuple[dict, dict]:
    chamadas = conversa.get("chamadas") or []
    uso = conversa.get("uso") if isinstance(conversa.get("uso"), dict) else {}
    comum = {"dia": _texto(conversa.get("dia")), "categoria": cat.CONVERSA, "ator": _texto(conversa.get("agente")),
             "ia": True}
    inicio = _batida(tipo="conversa", subtipo="pensando", **comum,
                     titulo=f"Agente Claude ({_texto(conversa.get('modelo'))}) analisa a fila",
                     detalhe={"modelo": _texto(conversa.get("modelo")), "pedido": _texto(conversa.get("pedido")),
                              "ferramentas": [_texto(c.get("ferramenta")) for c in chamadas if isinstance(c, dict)],
                              "usd": uso.get("usd", 0)})
    fim = _batida(tipo="conversa_fim", subtipo="resposta", **comum, titulo="Agente Claude conclui o expediente",
                  detalhe={"resposta": _texto(conversa.get("resposta")), "parada": _texto(conversa.get("parada"))})
    return inicio, fim


def _batida_do_achado(achado: dict, dia_padrao: str) -> dict | None:
    tipo = _texto(achado.get("tipo"))
    subtipo = cat.subtipo_do_achado(tipo)
    if subtipo is None:
        return None
    return _batida(dia=_texto(achado.get("dia")) or dia_padrao, tipo="achado", categoria=cat.CONVERSA,
                   subtipo=subtipo, ator=_texto(achado.get("agente")), caso=_texto(achado.get("caso")),
                   ref=_texto(achado.get("ref")), titulo=cat.ROTULO_DO_ACHADO.get(tipo, tipo.replace("_", " ")),
                   detalhe={"tipo": tipo, "descricao": _texto(achado.get("descricao"))})


def _montar_dia(dia: str, linhas: list[dict], conversas: dict, achados: dict, ordem: dict) -> list[dict]:
    """Batidas de um dia, exceto as entregas (que vêm antes)."""
    acoes_por_ator: dict[str, int] = defaultdict(int)
    for linha in linhas:
        acoes_por_ator[_texto(linha.get("agente"))] += 1
    extras = sorted({a for a in list(conversas) + list(achados) if a and a not in acoes_por_ator},
                    key=lambda a: (ordem.get(a, LONGE), a))
    saida: list[dict] = []

    def abrir(ator):
        saida.extend(_batidas_da_conversa(c)[0] for c in conversas.get(ator, []))

    def fechar(ator):
        saida.extend(achados.get(ator, []))
        saida.extend(_batidas_da_conversa(c)[1] for c in conversas.get(ator, []))

    vistos: dict[str, int] = defaultdict(int)
    for linha in linhas:
        ator = _texto(linha.get("agente"))
        if vistos[ator] == 0:
            while extras and ordem.get(extras[0], LONGE) < ordem.get(ator, LONGE):
                extra = extras.pop(0)
                abrir(extra)
                fechar(extra)
            abrir(ator)
        saida.append(_batida_da_acao(linha))
        vistos[ator] += 1
        if vistos[ator] == acoes_por_ator[ator]:
            fechar(ator)
    for extra in extras:
        abrir(extra)
        fechar(extra)
    saida.extend(achados.get("", []))
    return saida


def _calcular_entregas(batidas: list[dict]) -> None:
    """A pasta de um item anda até quem age a seguir nele; no estado final, vai para o Arquivo.

    Vale para toda ação, mude o estado ou não (ex.: o ateste não muda o estado, mas a pasta volta ao contas a
    pagar), para que a posição da pasta no palco seja sempre a de quem vai mexer nela."""
    proxima: dict[int, int] = {}
    ultima_por_ref: dict[str, int] = {}
    for indice in range(len(batidas) - 1, -1, -1):
        b = batidas[indice]
        if b["tipo"] == "acao" and b["ref"]:
            if b["ref"] in ultima_por_ref:
                proxima[indice] = ultima_por_ref[b["ref"]]
            ultima_por_ref[b["ref"]] = indice
    for indice, b in enumerate(batidas):
        if b["tipo"] != "acao" or not b["ref"]:
            continue
        if b["ok"] and b["estado_depois"] != b["estado_antes"] and estado_final(b["estado_depois"]):
            b["entrega"] = {"de": b["ator"], "para": "arquivo"}
        elif indice in proxima and batidas[proxima[indice]]["ator"] != b["ator"]:
            b["entrega"] = {"de": b["ator"], "para": batidas[proxima[indice]]["ator"]}


def _batidas_do_fim(resumo: dict, dia: str, batidas: list[dict]) -> list[dict]:
    ultimo_ator = {b["ref"]: b["ator"] for b in batidas if b["tipo"] == "acao" and b["ref"]}
    fim = [_batida(dia=dia, tipo="parada", categoria=cat.CONVERSA, subtipo="parada", ator="",
                   titulo=_texto(resumo.get("motivo_parada")) or "fim da rodada",
                   detalhe={"motivo_parada": _texto(resumo.get("motivo_parada"))})]
    for diag in resumo.get("diagnosticos") or []:
        if not isinstance(diag, dict):
            continue
        saidas = [s for s in diag.get("saidas") or [] if isinstance(s, dict)]
        quem = next((s["quem_pode"][0] for s in saidas if s.get("quem_pode")), "")
        ref = _texto(diag.get("ref"))
        fim.append(_batida(dia=dia, tipo="travado", categoria=cat.CONVERSA, subtipo="travado",
                           ator=ultimo_ator.get(ref) or quem, caso=_texto(diag.get("caso")), ref=ref,
                           titulo=f"Parado em {_texto(diag.get('rotulo') or diag.get('estado')) or '?'}",
                           detalhe={k: diag.get(k) for k in ("estado", "rotulo", "saidas", "notas_sem_ateste",
                                                             "ultimas_falhas") if k in diag}))
    return fim


# ------------------------------------------------------------------ montagem
def carregar_planta(caminho: Path | str | None = None) -> dict:
    return json.loads(Path(caminho or PLANTA_PADRAO).read_text(encoding="utf-8"))


def carregar_acervo(raiz: Path | str | None = None):
    """Acervo do repositório (só YAML, sem Django), ou ``None`` se não houver."""
    from simulacao.carga import Acervo

    try:
        return Acervo.carregar(raiz or ACERVO_PADRAO)
    except (OSError, KeyError, TypeError, ValueError):
        return None


def normalizar(artefatos: Artefatos, *, acervo=None, planta: dict | None = None) -> dict:
    """Linha do tempo da rodada (``PLANO.md``, seção 1.5)."""
    planta = planta or carregar_planta()
    trace = artefatos.trace or []
    resumo = artefatos.resumo or {}
    conversas_lista = artefatos.agentes or []
    avisos = list(artefatos.avisos)
    if artefatos.trace is None:
        avisos.append("rodada sem trace.jsonl")
    if artefatos.resumo is None:
        avisos.append("rodada sem resumo.json")

    elenco = montar_elenco(artefatos, acervo, planta)
    ordem = {p["chave"]: i for i, p in enumerate(elenco)}

    periodo = [p for p in (resumo.get("periodo") or []) if _data(p)]
    dias_trace = sorted({_texto(linha.get("dia")) for linha in trace if _data(linha.get("dia"))})
    inicio = _data(periodo[0]) if periodo else (_data(dias_trace[0]) if dias_trace else None)
    fim = _data(periodo[-1]) if periodo else (_data(dias_trace[-1]) if dias_trace else None)

    ids = [_texto(c) for c in resumo.get("casos") or []] or sorted(
        {_texto(linha.get("caso")) for linha in trace if linha.get("caso")})
    cena = artefatos.cena or {}
    aproximadas = False
    if isinstance(cena.get("entregas"), list):
        entregas = [e for e in cena["entregas"] if isinstance(e, dict)]
    else:
        aproximadas = True
        entregas = _entregas_do_acervo(ids, acervo, elenco, inicio)
        com_entrega = {e["caso"] for e in entregas if e["tipo"] == "chegada"}
        entregas += _entregas_do_trace([i for i in ids if i not in com_entrega], trace)

    dias = sorted(set(_dias_uteis(inicio, fim) if inicio and fim else [])
                  | set(dias_trace) | {e["dia"] for e in entregas if _data(e.get("dia"))})

    linhas_por_dia: dict[str, list[dict]] = defaultdict(list)
    for linha in trace:
        linhas_por_dia[_texto(linha.get("dia"))].append(linha)
    conversas: dict[str, dict[str, list]] = defaultdict(lambda: defaultdict(list))
    for conversa in conversas_lista:
        conversas[_texto(conversa.get("dia"))][_texto(conversa.get("agente"))].append(conversa)
    achados: dict[str, dict[str, list]] = defaultdict(lambda: defaultdict(list))
    ultimo_dia = dias[-1] if dias else ""
    for achado in resumo.get("achados") or []:
        if isinstance(achado, dict):
            batida = _batida_do_achado(achado, ultimo_dia)
            if batida is not None:
                achados[batida["dia"]][batida["ator"]].append(batida)
    entregas_por_dia: dict[str, list[dict]] = defaultdict(list)
    for entrega in entregas:
        entregas_por_dia[_texto(entrega.get("dia"))].append(entrega)

    batidas: list[dict] = []
    for dia in dias:
        batidas.extend(_batida_da_entrega(e) for e in sorted(entregas_por_dia.get(dia, []),
                                                             key=lambda e: e.get("ordem", 0)))
        batidas.extend(_montar_dia(dia, linhas_por_dia.get(dia, []), conversas.get(dia, {}),
                                   achados.get(dia, {}), ordem))
    _calcular_entregas(batidas)
    narrar(batidas, elenco, planta, estado_final)
    if resumo:
        batidas.extend(_batidas_do_fim(resumo, ultimo_dia, batidas))
    for i, batida in enumerate(batidas):
        batida["i"] = i

    casos = {}
    titulos = {k: v.get("titulo", "") for k, v in (cena.get("casos") or {}).items() if isinstance(v, dict)}
    for caso_id in ids:
        caso = acervo.casos.get(caso_id) if acervo is not None else None
        casos[caso_id] = {"titulo": titulos.get(caso_id) or (caso.titulo if caso else ""), "situacao": "",
                          "estado_final": "", "esperado": ""}
    for correcao in resumo.get("correcoes") or []:
        if isinstance(correcao, dict) and correcao.get("caso"):
            casos.setdefault(correcao["caso"], {})
            casos[correcao["caso"]].update({"titulo": _texto(correcao.get("titulo")) or casos[correcao["caso"]].get(
                "titulo", ""), "situacao": _texto(correcao.get("situacao")),
                "estado_final": _texto(correcao.get("estado")), "esperado": _texto(correcao.get("esperado"))})

    agentes_resumo = resumo.get("agentes") if isinstance(resumo.get("agentes"), dict) else None
    return {
        "versao": VERSAO,
        "rodada": {"nome": artefatos.nome, "periodo": [str(inicio), str(fim)] if inicio and fim else [],
                   "dias_uteis": dias, "motivo_parada": _texto(resumo.get("motivo_parada")),
                   "acoes": resumo.get("acoes", len(trace)), "acoes_falhas": resumo.get("acoes_falhas"),
                   "situacoes": resumo.get("situacoes") or {},
                   "usd": (agentes_resumo or {}).get("usd", 0), "com_ia": bool(agentes_resumo or conversas_lista),
                   "chegadas_aproximadas": aproximadas, "avisos": avisos},
        "elenco": elenco,
        "casos": casos,
        "batidas": batidas,
    }
