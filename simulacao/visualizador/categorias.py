"""Categorias de animação: cada batida da linha do tempo cai numa de oito.

Prioridade para uma ação do trace: erro de servidor → recusa (subtipo ``bug``); ``ok = false`` → recusa;
tabela explícita; prefixo do código; padrão ``encaminhar``. Ação nova nunca quebra a classificação.
"""

from __future__ import annotations

CORREIO = "correio"
DIGITAR = "digitar"
ANEXAR = "anexar"
CARIMBAR = "carimbar"
DINHEIRO = "dinheiro"
ENCAMINHAR = "encaminhar"
RECUSA = "recusa"
CONVERSA = "conversa"

CATEGORIAS = (CORREIO, DIGITAR, ANEXAR, CARIMBAR, DINHEIRO, ENCAMINHAR, RECUSA, CONVERSA)

TABELA = {
    # Digitar: cadastro e preenchimento de dados.
    "criar_processo": DIGITAR, "registrar_nota_fiscal": DIGITAR, "cadastrar_diaria": DIGITAR,
    "solicitar": DIGITAR, "pedir_reembolso": DIGITAR, "conceder_suprimento": DIGITAR,
    "lancar_despesa": DIGITAR, "informar_calculo": DIGITAR, "corrigir_capa": DIGITAR, "revisar": DIGITAR,
    # Anexar: documento juntado à pasta.
    "anexar_documento": ANEXAR, "anexar_comprovantes": ANEXAR, "anexar_documentos_diaria": ANEXAR,
    "anexar_guia": ANEXAR,
    # Carimbar: aprovação, ateste, conferência.
    "autorizar": CARIMBAR, "atestar_nota": CARIMBAR, "conferir": CARIMBAR, "contabilizar": CARIMBAR,
    "aprovar_conselho": CARIMBAR, "aprovar": CARIMBAR, "aceitar": CARIMBAR, "encerrar": CARIMBAR,
    # Dinheiro: empenho, pagamento, recolhimento.
    "empenhar": DINHEIRO, "lancar": DINHEIRO, "registrar_comprovante": DINHEIRO,
    "enviar_para_pagamento": DINHEIRO, "confirmar_recolhimento": DINHEIRO, "registrar_recolhimento": DINHEIRO,
    "agrupar_retencoes": DINHEIRO,
    # Encaminhar: a pasta passa adiante.
    "enviar_para_autorizacao": ENCAMINHAR, "avancar_para_pagamento": ENCAMINHAR, "enviar": ENCAMINHAR,
    "pautar_conselho": ENCAMINHAR, "arquivar": ENCAMINHAR, "gerar_lote_reinf": ENCAMINHAR,
    "transmitir_reinf": ENCAMINHAR,
    # Recusa: devolução, desfazimento, cancelamento.
    "recusar_autorizacao": RECUSA, "recusar_conselho": RECUSA, "recusar_contabilizacao": RECUSA,
    "devolver_para_correcao": RECUSA, "desfazer_lancamento": RECUSA, "cancelar": RECUSA,
}

# Reserva para códigos fora da tabela (transições novas do YAML do workflow). Ordem importa.
PREFIXOS = (
    ("recusar", RECUSA), ("devolver", RECUSA), ("desfazer", RECUSA), ("cancelar", RECUSA), ("glosar", RECUSA),
    ("anexar", ANEXAR),
    ("aprovar", CARIMBAR), ("autorizar", CARIMBAR), ("atestar", CARIMBAR), ("aceitar", CARIMBAR),
    ("conferir", CARIMBAR), ("contabilizar", CARIMBAR), ("encerrar", CARIMBAR),
    ("pagar", DINHEIRO), ("lancar", DINHEIRO), ("empenhar", DINHEIRO), ("recolher", DINHEIRO),
    ("cadastrar", DIGITAR), ("criar", DIGITAR), ("registrar", DIGITAR), ("informar", DIGITAR),
    ("corrigir", DIGITAR), ("pedir", DIGITAR), ("solicitar", DIGITAR), ("revisar", DIGITAR),
)

# Tipos de achado do resumo.json que viram batida: tipo → subtipo da categoria "conversa".
SUBTIPO_DO_ACHADO = {
    "contato_externo": "telefone",
    "observacao_agente": "observacao",
    "observacao_do_beneficiario": "observacao",
    "pergunta_de_regra": "pergunta",
}
ROTULO_DO_ACHADO = {
    "contato_externo": "contato externo",
    "observacao_agente": "observação do agente",
    "observacao_do_beneficiario": "observação do beneficiário",
    "pergunta_de_regra": "pergunta de regra",
    "agente_sem_decisao": "agente sem decisão",
    "recolhimento_em_atraso": "recolhimento em atraso",
    "documento_sem_tipo": "documento sem tipo",
    "decisao": "decisão",
}
# Achados que repetem uma linha do trace: não viram batida.
ACHADOS_DO_TRACE = {"erro_servidor", "sem_tela", "falha_sem_explicacao"}


def categoria_da_acao(acao: str, ok: bool = True, erro_servidor: str = "") -> tuple[str, str]:
    """(categoria, subtipo) de uma linha do trace."""
    if erro_servidor:
        return RECUSA, "bug"
    if not ok:
        return RECUSA, "recusada"
    acao = acao or ""
    if acao in TABELA:
        return TABELA[acao], ""
    for prefixo, categoria in PREFIXOS:
        if acao.startswith(prefixo):
            return categoria, ""
    return ENCAMINHAR, ""


def subtipo_do_achado(tipo: str) -> str | None:
    """Subtipo de conversa do achado, ``"aviso"`` para tipos desconhecidos, ``None`` se não vira batida."""
    if tipo in ACHADOS_DO_TRACE:
        return None
    return SUBTIPO_DO_ACHADO.get(tipo, "aviso")
