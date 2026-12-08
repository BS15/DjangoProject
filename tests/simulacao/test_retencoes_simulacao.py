"""Simulação do ciclo das retenções: agrupar no mês seguinte, guia antes da autorização, comprovante depois do
pagamento da guia, recolhimento RECOLHIDO e lote da EFD-Reinf; desvios plantados (nota cancelada, comprovante
antes do pagamento, guia depois do prazo legal). Ver simulacao/README.md."""

import pytest

from simulacao.management.commands.simular import rodar
from simulacao.navegacao import _ColetorDeFormularios

pytestmark = pytest.mark.django_db(transaction=False)


def test_coletor_envia_todos_os_campos_ocultos_repetidos():
    coletor = _ColetorDeFormularios()
    coletor.feed('<form action="/x/"><input type="hidden" name="ids" value="1">'
                 '<input type="hidden" name="ids" value="2"><input type="hidden" name="u" value="3"></form>')
    (form,) = coletor.formularios
    assert form["ocultos"] == {"ids": ["1", "2"], "u": "3"}


def test_ciclo_das_retencoes_ate_a_reinf(tmp_path):
    rodada, correcoes, relatorio = rodar(["C29", "C31", "C33"], saida=tmp_path)
    por_caso = {c.caso: c for c in correcoes}
    ctx = rodada.contexto

    # C29: três recolhimentos separados (6147, INSS e ISS de São José), todos recolhidos e arquivados.
    # (a rodada é desfeita no fim: confere-se pelo resumo.json)
    import json

    resumo = json.loads((tmp_path / "resumo.json").read_text(encoding="utf-8"))
    do_c29 = {r["codigo"]: r for r in resumo["recolhimentos"] if "C29" in r["casos"]}
    assert set(do_c29) == {"6147", "1162", "ISS-SJ"}
    assert do_c29["ISS-SJ"]["subtipo"] == "ISS - SÃO JOSÉ"
    assert all(r["guia"] and r["comprovante"] and r["estado"] == "ARQUIVADO" for r in do_c29.values())
    assert por_caso["C29"].situacao in ("CONFERE", "DIVERGE")
    assert not any("base esperada" in d for d in por_caso["C29"].detalhes)  # INSS sobre a mão de obra

    # O processo de recolhimento nasce com o credor do código e só vai para autorização com a guia.
    assert any(r.acao == "anexar_guia" and r.ok for r in rodada.registros)

    # Desvio plantado: confirmar o recolhimento antes da baixa (sem comprovante do banco) é recusado.
    desvio = next(r for r in rodada.registros if r.dados.get("desvio") == "confirmar_antes_da_baixa")
    assert not desvio.ok

    # C33: dezembro chega depois do prazo legal: a guia sai com multa e juros e o painel avisa (achado, não
    # bloqueio); lote 12/2026 com R-2010.
    atrasos = [a for a in ctx.achados if a["tipo"] == "recolhimento_em_atraso"]
    assert atrasos and all("GeCap avisou" in a["descricao"] for a in atrasos), atrasos
    assert any("R2010_CNPJ_13186091000143_202612" in n for n in ctx.lotes_reinf["2026-12"]["xmls"])
    assert por_caso["C33"].defeitos[0]["id"] == "D22"

    # C31: NF cancelada → processo cancelado; o corretor diz se a retenção foi para recolhimento (D20).
    assert por_caso["C31"].estado == "CANCELADO / ANULADO"
    assert por_caso["C31"].defeitos[0]["id"] == "D20"
    assert "Recolhimentos das retenções e EFD-Reinf" in relatorio.read_text(encoding="utf-8")


class OperadorRoteirizado:
    """Faz o papel do modelo no operador de retenções: olha a tela e age no que o pedido do dia aponta."""

    def __init__(self):
        self.n = 0
        self.conversas = {}

    def __call__(self, request):
        import json
        import re

        import httpx2

        from tests.simulacao.test_agentes_claude import _resultados

        corpo = json.loads(request.content)
        self.n += 1
        thread = corpo.get("thread") or {}
        mensagens = (self.conversas[thread["previous_message_id"]] + corpo["messages"]
                     if thread.get("type") == "continue" else corpo["messages"])
        pedido = mensagens[0]["content"]
        pedido = pedido if isinstance(pedido, str) else " ".join(b.get("text", "") for b in pedido)
        voltas = sum(1 for m in mensagens if m["role"] == "assistant")
        ultimos = " ".join(_resultados(mensagens))
        chamadas = []
        if voltas == 0:
            if "competência já encerrada" in pedido:
                chamadas = [("ver_retencoes", {})]
            chamadas += [("anexar_guia", {"recolhimento": int(r)})
                         for r in re.findall(r"recolhimento:(\d+) .*falta a guia", pedido)]
            chamadas += [("confirmar_recolhimento", {"recolhimento": int(r)})
                         for r in re.findall(r"recolhimento:(\d+) .*falta confirmar", pedido)]
            chamadas += [("gerar_lote_reinf", {"competencia": comp})
                         for comp in re.findall(r"EFD-Reinf (\d\d/\d{4})", pedido)]
        elif voltas == 1 and "retencao:" in ultimos:
            ids = [int(i) for i in re.findall(r"retencao:(\d+) · código \S+ · competência \d\d/\d{4}", ultimos)]
            chamadas = [("agrupar_retencoes", {"retencoes": ids})] if ids else []
        uso = {"input_tokens": 500, "output_tokens": 50, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}
        if chamadas:
            conteudo = [{"type": "tool_use", "id": f"toolu_{self.n}_{i}", "name": nome, "input": entrada}
                        for i, (nome, entrada) in enumerate(chamadas)]
            parada = "tool_use"
        else:
            conteudo, parada = [{"type": "text", "text": "Feito."}], "end_turn"
        resposta = {"id": f"msg_{self.n}", "type": "message", "role": "assistant", "model": corpo["model"],
                    "content": conteudo, "stop_reason": parada, "stop_sequence": None, "usage": uso}
        self.conversas[resposta["id"]] = mensagens + [{"role": "assistant", "content": conteudo}]
        return httpx2.Response(200, json=resposta)


def test_operador_de_retencoes_com_ia_agrupa_registra_e_gera_reinf(tmp_path):
    anthropic = pytest.importorskip("anthropic")
    httpx2 = pytest.importorskip("httpx2")
    from simulacao.ia import ConfigIA

    cliente = anthropic.Anthropic(api_key="teste",
                                  http_client=httpx2.Client(transport=httpx2.MockTransport(OperadorRoteirizado())))
    ia = ConfigIA.montar(["operador_retencoes"], ambiente={}, cliente=cliente, limite_usd=5)
    assert ia.modelos["operador_retencoes"] == "claude-sonnet-5-5"
    rodada, correcoes, _ = rodar(["C18"], saida=tmp_path, ia=ia)
    (c18,) = correcoes
    assert c18.situacao == "CONFERE", c18.detalhes
    ferramentas = {ch["ferramenta"] for c in ia.conversas for ch in c.chamadas}
    assert {"ver_retencoes", "agrupar_retencoes", "anexar_guia", "confirmar_recolhimento", "gerar_lote_reinf"} <= ferramentas
    assert "2027-01" in rodada.contexto.lotes_reinf


def test_persona_traz_o_manual_do_setor_e_agente_registra_pergunta_de_regra(tmp_path):
    """Regras decididas ficam num manual único lido por todos os agentes; regra ausente vira pergunta no
    relatório e o agente segue com o padrão."""
    from simulacao.agentes import KitOrdenador, persona
    from simulacao.carga import Acervo
    from simulacao.politicas import Contexto

    ctx = Contexto(Acervo.carregar(), mundo=None)
    ctx.dia = None
    texto = persona(ctx, "ordenador", "diego_farias")
    assert "Manual do setor financeiro" in texto and "Certidões de regularidade" in texto

    kit = KitOrdenador.__new__(KitOrdenador)
    kit.ctx, kit.balcao = ctx, type("B", (), {"chave": "diego_farias"})()
    assert "Siga com o padrão" in kit.registrar_pergunta_de_regra("Empenho posterior exige reconhecimento?", "segui")
    assert ctx.achados[-1]["tipo"] == "pergunta_de_regra"
