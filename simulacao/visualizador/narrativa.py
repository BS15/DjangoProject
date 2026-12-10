"""Frase de cada batida, em três linhas: o que a pessoa está fazendo, o resultado e o encaminhamento.

Ex.: "Empenhando o processo 6 (C02)" / "Processo empenhado com sucesso" / "Segue para Isabel Costa (Fiscais)
para atestar a nota". Em falha: "Processo não empenhado: <motivo da tela>" / "Segue com Elisa Souza para
desfazer o lançamento". O motivo vem da mensagem de erro da tela (a mais específica), da resposta JSON, da
observação do Balcão ou do traceback, nessa ordem.
"""

from __future__ import annotations

import json
import re

# acao → (gerúndio, particípio, infinitivo com complemento)
VERBOS = {
    "criar_processo": ("Cadastrando", "cadastrado", "cadastrar o processo"),
    "registrar_nota_fiscal": ("Registrando a nota fiscal de", "com nota fiscal registrada", "registrar a nota fiscal"),
    "anexar_documento": ("Anexando documento a", "com documento anexado", "anexar documento"),
    "empenhar": ("Empenhando", "empenhado", "empenhar"),
    "atestar_nota": ("Atestando a nota de", "com nota atestada", "atestar a nota"),
    "avancar_para_pagamento": ("Avançando para pagamento", "avançado para pagamento", "avançar para pagamento"),
    "enviar_para_autorizacao": ("Enviando para autorização", "enviado para autorização",
                                "enviar para autorização"),
    "autorizar": ("Autorizando", "autorizado", "autorizar"),
    "recusar_autorizacao": ("Recusando a autorização de", "com autorização recusada", "recusar a autorização"),
    "lancar": ("Lançando o pagamento de", "lançado para pagamento", "lançar o pagamento"),
    "desfazer_lancamento": ("Desfazendo o lançamento de", "com lançamento desfeito", "desfazer o lançamento"),
    "registrar_comprovante": ("Registrando o comprovante de pagamento de", "pago",
                              "registrar o comprovante de pagamento"),
    "conferir": ("Conferindo", "conferido", "conferir"),
    "contabilizar": ("Contabilizando", "contabilizado", "contabilizar"),
    "recusar_contabilizacao": ("Recusando a contabilização de", "com contabilização recusada",
                               "recusar a contabilização"),
    "pautar_conselho": ("Pautando para o Conselho Fiscal", "pautado para o Conselho Fiscal", "pautar no Conselho"),
    "aprovar_conselho": ("Aprovando no Conselho Fiscal", "aprovado pelo Conselho Fiscal", "aprovar no Conselho"),
    "recusar_conselho": ("Recusando no Conselho Fiscal", "recusado pelo Conselho Fiscal", "recusar no Conselho"),
    "arquivar": ("Arquivando", "arquivado", "arquivar"),
    "cancelar": ("Cancelando", "cancelado", "cancelar"),
    "corrigir_capa": ("Corrigindo a capa de", "com capa corrigida", "corrigir a capa"),
    "devolver_para_correcao": ("Devolvendo para correção", "devolvido para correção", "devolver para correção"),
    "cadastrar_diaria": ("Cadastrando", "cadastrada", "cadastrar a diária"),
    "solicitar": ("Solicitando", "solicitado", "solicitar"),
    "revisar": ("Revisando", "revisado", "revisar"),
    "aprovar": ("Aprovando", "aprovado", "aprovar"),
    "enviar_para_pagamento": ("Enviando para pagamento", "enviado para pagamento", "enviar para pagamento"),
    "anexar_comprovantes": ("Anexando comprovantes a", "com comprovantes anexados", "anexar os comprovantes"),
    "anexar_documentos_diaria": ("Anexando documentos a", "com documentos anexados", "anexar documentos"),
    "enviar": ("Enviando", "enviado", "enviar"),
    "encerrar": ("Encerrando", "encerrado", "encerrar"),
    "aceitar": ("Aceitando", "aceito", "aceitar"),
    "pedir_reembolso": ("Pedindo", "pedido", "pedir o reembolso de combustível"),
    "informar_calculo": ("Informando o cálculo de", "com cálculo informado", "informar o cálculo"),
    "conceder_suprimento": ("Concedendo", "concedido", "conceder o suprimento"),
    "lancar_despesa": ("Lançando despesa em", "com despesa lançada", "lançar despesa"),
    "agrupar_retencoes": ("Agrupando retenções em", "com retenções agrupadas", "agrupar as retenções"),
    "anexar_guia": ("Anexando a guia de", "com guia anexada", "anexar a guia"),
    "confirmar_recolhimento": ("Confirmando", "recolhido", "confirmar o recolhimento"),
    "registrar_recolhimento": ("Registrando", "recolhido", "registrar o recolhimento"),
    "gerar_lote_reinf": ("Gerando o lote da EFD-Reinf de", "gerado", "gerar o lote da EFD-Reinf"),
    "transmitir_reinf": ("Transmitindo a EFD-Reinf de", "transmitido", "transmitir a EFD-Reinf"),
}

# tipo do ref → (nome com artigo, nome curto, gênero)
OBJETOS = {
    "processo": ("o processo", "Processo", "m"),
    "diaria": ("a diária", "Diária", "f"),
    "reembolso": ("o reembolso", "Reembolso", "m"),
    "prestacao": ("a prestação de contas", "Prestação de contas", "f"),
    "suprimento": ("o suprimento", "Suprimento", "m"),
    "prestacao_suprimento": ("a prestação do suprimento", "Prestação do suprimento", "f"),
    "recolhimento": ("o recolhimento", "Recolhimento", "m"),
    "reinf": ("a competência", "Competência", "f"),
}
MENSAGENS_GENERICAS = ("erro ao salvar", "verifique os campos", "nenhum processo foi atualizado.")
LIMITE_MOTIVO = 220


def _verbos(acao: str) -> tuple[str, str, str]:
    if acao in VERBOS:
        return VERBOS[acao]
    legivel = acao.replace("_", " ")
    return (f"Executando {legivel} em", f"com {legivel} feito", legivel)


def _feminino(participio: str, genero: str) -> str:
    """Concorda o particípio simples com o objeto (empenhado → empenhada); expressões com "com" não mudam."""
    if genero != "f" or participio.startswith("com "):
        return participio
    primeira, _, resto = participio.partition(" ")
    if primeira.endswith("o"):
        primeira = primeira[:-1] + "a"
    return f"{primeira} {resto}".strip()


CONTRACOES = {("de", "o"): "do", ("de", "a"): "da", ("em", "o"): "no", ("em", "a"): "na", ("a", "o"): "ao",
              ("a", "a"): "à"}


def contrair(prefixo: str, objeto: str) -> str:
    """'Anexando documento a' + 'o processo 2' → 'Anexando documento ao processo 2'."""
    if not objeto:
        return prefixo
    inicio, _, ultima = prefixo.rpartition(" ")
    artigo, _, resto = objeto.partition(" ")
    contracao = CONTRACOES.get((ultima, artigo))
    if contracao and inicio:
        return f"{inicio} {contracao} {resto}"
    return f"{prefixo} {objeto}"


def descrever_ref(ref: str) -> tuple[str, str, str]:
    """('o processo 6', 'Processo 6', gênero)."""
    if not ref:
        return "", "", "m"
    tipo, _, numero = ref.partition(":")
    artigo, curto, genero = OBJETOS.get(tipo, (f"o item {tipo}", tipo.capitalize() or "Item", "m"))
    return f"{artigo} {numero}".strip(), f"{curto} {numero}".strip(), genero


def motivo_da_falha(detalhe: dict) -> str:
    erros = [texto for nivel, texto in detalhe.get("mensagens") or [] if nivel in ("error", "warning") and texto]
    especificos = [e for e in erros if not any(g in e.lower() for g in MENSAGENS_GENERICAS)] or erros
    motivo = max(especificos, key=len) if especificos else ""
    if motivo.lower().startswith("nenhum processo foi atualizado."):
        motivo = motivo.split(".", 1)[1].strip()
    if not motivo:
        resposta = detalhe.get("resposta") or ""
        bruto = resposta.split("|", 1)[1].strip() if "|" in resposta else resposta
        try:
            corpo = json.loads(bruto)
            motivo = corpo.get("erro") or corpo.get("mensagem") or "" if isinstance(corpo, dict) else ""
        except ValueError:
            motivo = ""
        motivo = motivo or detalhe.get("observacao") or detalhe.get("sem_tela") or ""
        if not motivo and detalhe.get("erro_servidor"):
            motivo = "erro do servidor: " + detalhe["erro_servidor"].strip().splitlines()[-1]
        motivo = motivo or re.sub(r"^HTTP \d+\s*\|?\s*", "", resposta)
    motivo = re.sub(r"^Processo #\d+:\s*", "", motivo.strip())
    return motivo if len(motivo) <= LIMITE_MOTIVO else motivo[:LIMITE_MOTIVO - 1].rstrip() + "…"


def _quem(chave: str, pessoas: dict) -> str:
    pessoa = pessoas.get(chave)
    if not pessoa:
        return {"arquivo": "o Arquivo", "mundo": "o Mundo Externo"}.get(chave, chave)
    return f"{pessoa['nome']} ({pessoa['zona_nome']})" if pessoa.get("zona_nome") else pessoa["nome"]


def narrar_acao(batida: dict, proxima: dict | None, pessoas: dict, estado_final: bool) -> dict:
    """Narrativa de uma batida de ação. ``proxima``: a próxima ação sobre o mesmo item (ou None)."""
    acao = batida["acao"]
    gerundio, participio, infinitivo = _verbos(acao)
    objeto, curto, genero = descrever_ref(batida["ref"])
    caso = f" ({batida['caso']})" if batida["caso"] else ""
    if objeto:
        fazendo = contrair(gerundio, objeto) + caso
    else:  # sem item ainda (ex.: cadastro recusado): "cadastrar a diária" → "Cadastrando a diária"
        complemento = infinitivo.partition(" ")[2]
        fazendo = f"{gerundio.split(' ')[0]} {complemento}".strip() + caso
    feminino = _feminino(participio, genero)
    if batida["ok"]:
        resultado = f"{curto or 'Item'} {feminino}" + ("" if participio.startswith("com ") else " com sucesso")
        if batida["estado_antes"] and batida["estado_depois"] and batida["estado_depois"] != batida["estado_antes"]:
            resultado += f" → {batida['estado_depois'].replace('_', ' ').upper()}"
    elif curto and not participio.startswith("com "):
        resultado = f"{curto} não {feminino}: {motivo_da_falha(batida['detalhe'])}"
    else:
        resultado = f"Não foi possível {infinitivo}: {motivo_da_falha(batida['detalhe'])}"

    if batida["ok"] and estado_final:
        encaminhamento = "Fim da tramitação: pasta vai para o Arquivo"
    elif proxima is not None:
        infinitivo = _verbos(proxima["acao"])[2]
        if proxima["ator"] == batida["ator"]:
            encaminhamento = f"Segue com {_quem(proxima['ator'], pessoas)} para {infinitivo}"
        else:
            encaminhamento = f"Encaminhado a {_quem(proxima['ator'], pessoas)} para {infinitivo}"
    elif batida["ok"]:
        encaminhamento = "Aguarda a próxima etapa"
    else:
        encaminhamento = "Fica parado nesta etapa"
    return {"fazendo": fazendo, "resultado": resultado, "encaminhamento": encaminhamento}


def narrar_entrega(batida: dict, pessoas: dict) -> dict:
    d = batida.get("detalhe") or {}
    canal = {"email": "por e-mail", "protocolo": "pelo protocolo", "sistema": "pelo sistema"}.get(d.get("canal", ""), "")
    if batida["tipo"] == "evento":
        fazendo = f"Aviso do mundo externo sobre o {batida['caso']}"
        resultado = (d.get("evento") or "evento").replace("_", " ").capitalize()
    else:
        fazendo = f"Chegada do {batida['caso']} {canal}".strip()
        resultado = d.get("mensagem") or "Documentos recebidos"
    return {"fazendo": fazendo, "resultado": resultado, "encaminhamento": f"Entregue a {_quem(batida['para'], pessoas)}"}


def narrar(batidas: list[dict], elenco: list[dict], planta: dict, estado_final) -> None:
    """Preenche ``narrativa`` em cada batida de ação, chegada e evento (as demais ficam com None)."""
    zonas = planta.get("zonas", {})
    pessoas = {p["chave"]: {**p, "zona_nome": (zonas.get(p["zona"]) or {}).get("nome", "")} for p in elenco}
    proxima: dict[int, int] = {}
    ultima_por_ref: dict[str, int] = {}
    for indice in range(len(batidas) - 1, -1, -1):
        b = batidas[indice]
        if b["tipo"] == "acao" and b["ref"]:
            if b["ref"] in ultima_por_ref:
                proxima[indice] = ultima_por_ref[b["ref"]]
            ultima_por_ref[b["ref"]] = indice
    for indice, b in enumerate(batidas):
        if b["tipo"] == "acao":
            seguinte = batidas[proxima[indice]] if indice in proxima else None
            final = bool(b["estado_depois"]) and b["estado_depois"] != b["estado_antes"] and estado_final(
                b["estado_depois"])
            b["narrativa"] = narrar_acao(b, seguinte, pessoas, final)
        elif b["tipo"] in ("chegada", "evento"):
            b["narrativa"] = narrar_entrega(b, pessoas)
