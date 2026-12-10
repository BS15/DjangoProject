"""Visualizador de rodadas: contrato dos artefatos e linha do tempo normalizada (simulacao/visualizador/PLANO.md).

Usa uma rodada sem IA gerada no próprio teste e um recorte de uma rodada real com agentes Claude
(``dados_visualizador/rodada4_recorte``: três dias da rodada C03–C14 de 08/12/2026, textos encurtados).
"""

import json
from pathlib import Path

import pytest

from simulacao.visualizador import categorias as cat
from simulacao.visualizador.__main__ import main
from simulacao.visualizador.artefatos import de_pasta, de_textos
from simulacao.visualizador.normalizar import (
    carregar_acervo,
    carregar_planta,
    normalizar,
)

RECORTE_IA = Path(__file__).parent / "dados_visualizador" / "rodada4_recorte"

# Ações vistas nas rodadas guardadas e numa rodada completa sem IA (PLANO.md, seção 3.1).
ACOES_REAIS = {
    "anexar_documento", "registrar_comprovante", "autorizar", "enviar_para_autorizacao", "lancar", "conferir",
    "aprovar_conselho", "contabilizar", "arquivar", "avancar_para_pagamento", "empenhar", "criar_processo",
    "registrar_nota_fiscal", "atestar_nota", "revisar", "enviar_para_pagamento", "cadastrar_diaria", "solicitar",
    "lancar_despesa", "anexar_comprovantes", "encerrar", "aceitar", "registrar_recolhimento",
    "confirmar_recolhimento", "pedir_reembolso", "informar_calculo", "anexar_guia", "agrupar_retencoes",
    "conceder_suprimento", "enviar", "anexar_documentos_diaria", "aprovar", "gerar_lote_reinf", "transmitir_reinf",
    "cancelar", "recusar_autorizacao", "desfazer_lancamento", "pautar_conselho", "recusar_conselho",
    "devolver_para_correcao", "recusar_contabilizacao", "corrigir_capa",
}
CAMPOS_DA_BATIDA = {"i", "dia", "tipo", "categoria", "subtipo", "ator", "para", "caso", "ref", "titulo", "ok",
                    "acao", "estado_antes", "estado_depois", "ia", "entrega", "narrativa", "detalhe"}


# ------------------------------------------------------------------ categorias
def test_toda_acao_real_tem_categoria_explicita():
    assert ACOES_REAIS <= set(cat.TABELA)
    assert set(cat.TABELA.values()) <= set(cat.CATEGORIAS)
    assert len(cat.CATEGORIAS) == 8


@pytest.mark.parametrize("acao, ok, erro, esperado", [
    ("autorizar", True, "", (cat.CARIMBAR, "")),
    ("autorizar", False, "", (cat.RECUSA, "recusada")),
    ("autorizar", True, "Traceback ...", (cat.RECUSA, "bug")),
    ("recusar_prestacao", True, "", (cat.RECUSA, "")),
    ("anexar_parecer", True, "", (cat.ANEXAR, "")),
    ("aprovar_glosa", True, "", (cat.CARIMBAR, "")),
    ("cancelar_por_vinculo", True, "", (cat.RECUSA, "")),
    ("transicao_inventada", True, "", (cat.ENCAMINHAR, "")),
    ("", True, "", (cat.ENCAMINHAR, "")),
])
def test_categoria_da_acao_prioridade_e_reserva(acao, ok, erro, esperado):
    assert cat.categoria_da_acao(acao, ok, erro) == esperado


def test_achados_que_repetem_o_trace_nao_viram_batida():
    assert cat.subtipo_do_achado("erro_servidor") is None
    assert cat.subtipo_do_achado("contato_externo") == "telefone"
    assert cat.subtipo_do_achado("tipo_novo") == "aviso"


# ------------------------------------------------------------------ leitura tolerante
def test_artefatos_invalidos_viram_aviso_e_nao_excecao():
    artefatos = de_textos("x", {"trace.jsonl": '{"dia": "2027-01-04", "agente": "elisa_souza"}\nnão é json\n[1]\n',
                                "resumo.json": "{quebrado"})
    assert len(artefatos.trace) == 1
    assert artefatos.resumo is None and artefatos.agentes is None
    assert len(artefatos.avisos) == 3

    linha = normalizar(artefatos, acervo=None)
    assert linha["versao"] == 1
    assert "rodada sem resumo.json" in linha["rodada"]["avisos"]
    (batida,) = [b for b in linha["batidas"] if b["tipo"] == "acao"]
    assert batida["categoria"] == cat.RECUSA  # sem "ok": tratada como falha
    assert batida["ator"] == "elisa_souza"


def test_pessoa_fora_da_planta_ganha_mesa_pela_regra_ou_avulsa():
    planta = carregar_planta()
    trace = [{"dia": "2027-01-04", "agente": f"nova_{i}", "acao": "x", "ok": True} for i in range(8)]
    linha = normalizar(de_textos("x", {"trace.jsonl": "\n".join(json.dumps(t) for t in trace)}),
                       acervo=carregar_acervo(), planta=planta)
    mesas = [p["mesa"] for p in linha["elenco"]]
    assert len(mesas) == len(set(mesas)) == 20  # 12 do acervo + 8 novas, nenhuma mesa repetida
    novas = [p for p in linha["elenco"] if p["chave"].startswith("nova_")]
    assert novas[0]["zona"] == "agentes"  # sem grupo: hot desk livre (hd4)
    assert any(p["zona"] == "avulsa" for p in novas)


# ------------------------------------------------------------------ rodada real com IA (recorte)
def test_recorte_real_com_ia_respeita_o_contrato():
    artefatos = de_pasta(RECORTE_IA)
    assert artefatos.avisos == []
    linha = normalizar(artefatos, acervo=carregar_acervo())

    assert linha["rodada"]["com_ia"] is True
    assert linha["rodada"]["chegadas_aproximadas"] is True  # rodada sem cena.json
    for batida in linha["batidas"]:
        assert set(batida) == CAMPOS_DA_BATIDA
        assert batida["categoria"] in cat.CATEGORIAS
    assert [b["i"] for b in linha["batidas"]] == list(range(len(linha["batidas"])))

    # Toda linha do trace vira exatamente uma batida de ação, na mesma ordem.
    trace = [json.loads(x) for x in (RECORTE_IA / "trace.jsonl").read_text(encoding="utf-8").splitlines()]
    acoes = [b for b in linha["batidas"] if b["tipo"] == "acao"]
    assert [(b["dia"], b["ator"], b["acao"], b["ref"]) for b in acoes] == [
        (t["dia"], t["agente"], t["acao"], t["ref"]) for t in trace]
    assert any(b["ia"] for b in acoes)

    # Cada conversa abre antes da primeira ação daquele agente no dia e fecha depois da última.
    for conversa in [b for b in linha["batidas"] if b["tipo"] == "conversa"]:
        fim = next(b for b in linha["batidas"][conversa["i"]:] if b["tipo"] == "conversa_fim"
                   and b["ator"] == conversa["ator"] and b["dia"] == conversa["dia"])
        do_agente = [b["i"] for b in acoes if b["ator"] == conversa["ator"] and b["dia"] == conversa["dia"]]
        assert all(conversa["i"] < i < fim["i"] for i in do_agente)

    # Chegada do C14 (suprimento) antes da primeira ação do caso, na mesa de quem a recebeu.
    chegada = next(b for b in linha["batidas"] if b["tipo"] == "chegada" and b["caso"] == "C14")
    primeira = next(b for b in acoes if b["caso"] == "C14")
    assert chegada["i"] < primeira["i"] and chegada["para"] == "elisa_souza"

    # Observações do agente viram batida; o fim traz a parada e os itens travados.
    assert any(b["tipo"] == "achado" and b["subtipo"] == "observacao" for b in linha["batidas"])
    assert linha["batidas"][-3]["tipo"] == "parada"
    assert {b["tipo"] for b in linha["batidas"][-2:]} == {"travado"}


# ------------------------------------------------------------------ rodada gerada (sem IA)
@pytest.mark.django_db(transaction=False)
def test_rodada_sem_ia_vira_linha_do_tempo_com_entregas_entre_mesas(tmp_path):
    from simulacao.management.commands.simular import rodar

    rodar(["C02"], saida=tmp_path)
    linha = normalizar(de_pasta(tmp_path), acervo=carregar_acervo())

    assert linha["rodada"]["com_ia"] is False
    assert linha["rodada"]["chegadas_aproximadas"] is False  # vieram do cena.json
    assert linha["casos"]["C02"]["situacao"] == "CONFERE"
    dias = linha["rodada"]["dias_uteis"]
    assert dias == sorted(dias) and dias[0] == linha["rodada"]["periodo"][0]

    batidas = linha["batidas"]
    assert batidas[0]["tipo"] == "chegada" and batidas[0]["caso"] == "C02"
    assert batidas[0]["para"] == "elisa_souza" and batidas[0]["subtipo"] == "email"
    assert any(b["tipo"] == "achado" and b["subtipo"] == "telefone" for b in batidas)  # pediu o boleto certo

    # Narrativa sobre o avatar: o que faz, o resultado e para quem segue (ou o motivo da falha).
    empenho = next(b["narrativa"] for b in batidas if b["acao"] == "empenhar")
    assert empenho["fazendo"].startswith("Empenhando o processo") and empenho["fazendo"].endswith("(C02)")
    assert empenho["resultado"].startswith("Processo") and "empenhado com sucesso" in empenho["resultado"]
    assert empenho["encaminhamento"] == "Encaminhado a Isabel Costa (Fiscais) para atestar a nota"
    recusa = next(b["narrativa"] for b in batidas if b["acao"] == "registrar_comprovante" and not b["ok"])
    assert "não pago: Soma dos comprovantes" in recusa["resultado"]
    assert recusa["encaminhamento"] == "Segue com Elisa Souza (Contas a Pagar) para desfazer o lançamento"
    assert next(b for b in batidas if b["acao"] == "arquivar")["narrativa"]["encaminhamento"].startswith("Fim")
    assert batidas[0]["narrativa"]["encaminhamento"] == "Entregue a Elisa Souza (Contas a Pagar)"
    assert all(b["narrativa"] for b in batidas if b["tipo"] in ("acao", "chegada", "evento"))

    entregas = [(b["acao"], b["entrega"]["de"], b["entrega"]["para"]) for b in batidas if b["entrega"]]
    assert ("enviar_para_autorizacao", "elisa_souza", "diego_farias") in entregas
    assert ("atestar_nota", "isabel_costa", "elisa_souza") in entregas
    assert entregas[-1] == ("arquivar", "elisa_souza", "arquivo")
    # Boleto pelo bruto: o comprovante é recusado e o lançamento desfeito.
    assert any(b["acao"] == "registrar_comprovante" and b["categoria"] == cat.RECUSA for b in batidas)

    # A linha do tempo é JSON puro (vai para o navegador como está).
    json.dumps(linha)


def test_cli_imprime_a_linha_do_tempo(capsys):
    assert main(["--json", str(RECORTE_IA), "--resumo"]) == 0
    saida = json.loads(capsys.readouterr().out)
    assert saida["por_tipo"]["acao"] == 12
    assert saida["rodada"]["com_ia"] is True


# ------------------------------------------------------------------ cena.json
@pytest.mark.django_db(transaction=False)
def test_rodada_grava_cena_json_sem_mudar_os_outros_artefatos(tmp_path):
    from simulacao.management.commands.simular import rodar

    rodada, _, _ = rodar(["C01", "C31"], saida=tmp_path)
    cena = json.loads((tmp_path / "cena.json").read_text(encoding="utf-8"))

    assert cena["versao"] == 1
    assert cena["elenco"]["elisa_souza"]["politica"] == "contas_a_pagar"
    assert cena["elenco"]["ana_ribeiro"]["politica"] == "ociosa"
    assert cena["casos"]["C01"]["fluxo"] == "processo"
    chegadas = {e["caso"]: e for e in cena["entregas"] if e["tipo"] == "chegada"}
    assert chegadas["C01"]["para"] == "elisa_souza" and chegadas["C01"]["canal"]
    (evento,) = [e for e in cena["entregas"] if e["tipo"] == "evento"]
    assert evento["caso"] == "C31" and evento["evento"] == "nota_cancelada_pelo_emitente"
    assert [e["ordem"] for e in cena["entregas"]] == list(range(len(cena["entregas"])))

    # trace.jsonl e resumo.json seguem o contrato anterior: só ações no trace, mesmas chaves no resumo.
    trace = [json.loads(x) for x in (tmp_path / "trace.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(trace) == len(rodada.registros)
    assert {tuple(sorted(t)) for t in trace} == {tuple(sorted(
        ["dia", "agente", "papel", "acao", "ref", "caso", "ok", "estado_antes", "estado_depois", "resposta",
         "mensagens", "erro_servidor", "sem_tela", "observacao", "dados"]))}
    resumo = json.loads((tmp_path / "resumo.json").read_text(encoding="utf-8"))
    assert resumo["acoes"] == len(trace)
    assert set(resumo) == {"casos", "dias_uteis", "periodo", "motivo_parada", "acoes", "acoes_falhas", "situacoes",
                           "achados_por_tipo", "correcoes", "recolhimentos", "reinf", "desvio_guia_sem_comprovante",
                           "achados", "diagnosticos", "agentes", "execucao", "placar"}  # execucao e placar: chaves novas, aditivas

    linha = normalizar(de_pasta(tmp_path), acervo=None)  # sem acervo: elenco e títulos vêm do cena.json
    assert linha["rodada"]["chegadas_aproximadas"] is False
    assert [p["chave"] for p in linha["elenco"]][:3] == ["carla_mendes", "diego_farias", "elisa_souza"]
    assert linha["casos"]["C01"]["titulo"]
    assert any(b["tipo"] == "evento" and b["caso"] == "C31" for b in linha["batidas"])
