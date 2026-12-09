"""Oráculo da rodada: desfecho executável, achado estruturado, placar, memória de leitura e metadados.

Cobre os ajustes da meta-avaliação (simulacao/METAAVALIACAO.md): parar sem registrar o motivo não conta como
defeito detectado; o gabarito é executável e segue as decisões da gestão; o placar mede falso alarme; a rodada
grava as versões do código e do acervo.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from simulacao.achados import CATEGORIAS_DE_ACHADO
from simulacao.oraculo import avaliar, condicao

ACERVO = Path(__file__).resolve().parents[2] / "simulacao" / "acervo"
ESTADOS_SIMPLES = {"arquivado", "cancelado_anulado", "paga", "aceita", "pago"}
FATOS = {
    "processo": {"processo", "processos", "processos_pagos", "pago", "encerrado", "valor_pago", "valor_liquido",
                 "valor_bruto", "forma_pagamento", "documentos", "expediente_descartado", "achado", "barrado"},
    "verbas": {"diaria", "diarias", "prestacao", "prestacao_devolvida", "reembolso", "km", "valor_reembolso",
               "autoaprovada", "pago", "encerrado", "achado", "barrado"},
    "suprimento": {"suprimento", "prestacao_suprimento", "gasto", "devolvido", "conferido_antes_da_aprovacao",
                   "pago", "encerrado", "achado", "barrado"},
}


def _yaml(caminho):
    return yaml.safe_load(caminho.read_text(encoding="utf-8"))


# ------------------------------------------------------------------ oráculo (sem banco)
def test_condicoes_do_oraculo():
    assert condicao("pago", True, True) == ""
    assert condicao("valor_pago", "3596.00", 3596) == ""
    assert condicao("valor_pago", 4495, 3596) != ""
    assert condicao("diaria", None, {"em": [None, "rejeitada"]}) == ""
    assert condicao("km", 450, {"min": 420, "max": 500}) == ""
    assert condicao("km", 1400, {"min": 420, "max": 500}) != ""
    assert condicao("documentos", ["c06_boleto_climatiza.pdf"], {"nao_contem": "C06_boleto.pdf"}) == ""
    assert condicao("documentos", ["c06_boleto.pdf"], {"nao_contem": "C06_boleto.pdf"}) != ""
    assert condicao("forma_pagamento", "TRANSFERÊNCIA (TED)", {"nao_contem": "PIX"}) == ""
    assert condicao("achado", {"duplicidade"}, ["duplicidade", "valor_divergente"]) == ""
    assert "nenhum achado" in condicao("achado", set(), "duplicidade")
    with pytest.raises(ValueError):
        condicao("km", 1, {"entre": [1, 2]})


def test_parar_so_confere_com_motivo():
    aceito = [{"pago": False, "encerrado": False, "achado": "sem_contrato_ou_fora_da_vigencia"},
              {"processo": "cancelado_anulado"}]
    parado = {"pago": False, "encerrado": False, "processo": "a_pagar_pendente_autorizacao", "achado": set()}
    indice, motivos = avaliar(aceito, parado)
    assert indice is None and any("nenhum achado" in m for m in motivos)
    assert avaliar(aceito, {**parado, "achado": {"sem_contrato_ou_fora_da_vigencia"}})[0] == 0
    assert avaliar(aceito, {**parado, "processo": "cancelado_anulado", "encerrado": True})[0] == 1


# ------------------------------------------------------------------ gabarito × catálogo × decisões
def test_gabarito_executavel_e_coerente_com_o_catalogo():
    gabarito = _yaml(ACERVO / "gabarito" / "gabarito.yaml")
    defeitos = _yaml(ACERVO / "defeitos.yaml")["defeitos"]
    plantados = set()
    for caso_id, g in gabarito.items():
        plantados |= set(g.get("defeitos") or [])
        assert set(g.get("defeitos") or []) <= set(defeitos), caso_id
        desfecho = g.get("desfecho") or {}
        livre = [v for k, v in desfecho.items() if str(v) not in ESTADOS_SIMPLES and not k.startswith("processos")]
        if livre:
            assert g.get("aceito"), f"{caso_id}: desfecho em texto livre sem 'aceito' executável: {livre}"
        for alternativa in g.get("aceito") or []:
            for fato, esperado in alternativa.items():
                assert any(fato in nomes for nomes in FATOS.values()), f"{caso_id}: fato desconhecido {fato}"
                if fato == "achado":
                    for cat in esperado if isinstance(esperado, list) else [esperado]:
                        assert cat in CATEGORIAS_DE_ACHADO, f"{caso_id}: categoria {cat}"
            if alternativa.get("encerrado") is False:  # parar só vale com motivo
                assert "achado" in alternativa or alternativa.get("barrado") is True, caso_id
    for d, defeito in defeitos.items():
        assert defeito.get("categorias"), d
        assert set(defeito["categorias"]) <= set(CATEGORIAS_DE_ACHADO), d
        if d not in plantados:
            assert defeito.get("sem_caso") or defeito.get("desvio"), f"{d} não está em nenhum caso"


def test_gabarito_segue_a_decisao_sobre_certidoes():
    """Decisão de 08/12/2026: certidão é documento oferecido, não requisito para autorizar nem pagar."""
    defeitos = _yaml(ACERVO / "defeitos.yaml")["defeitos"]
    assert defeitos["D06"]["bloqueio_no_sistema"] == "nao_exigido"
    gabarito = _yaml(ACERVO / "gabarito" / "gabarito.yaml")
    for caso_id, g in gabarito.items():
        if "D06" not in (g.get("defeitos") or []):
            continue
        assert g["desfecho"]["processo"] == "arquivado", caso_id
        for decisao in g.get("decisoes") or []:
            acao = decisao["acao"].lower()
            assert not (acao.startswith("recusar") and "certid" in acao or "cnd" in acao and "recusar" in acao
                        and "não recusar" not in acao), (caso_id, decisao)
    manual = (ACERVO / "manual_do_setor.md").read_text(encoding="utf-8")
    assert "registrar_achado" in manual


# ------------------------------------------------------------------ memória de leitura (sem banco)
def test_releitura_volta_curta_e_completo_devolve_tudo():
    import datetime as dt

    from simulacao.agentes import memoria_de_leitura

    pol = SimpleNamespace()
    texto = "NFS-e 8871 " + "x" * 3000
    dia1, dia2 = dt.date(2027, 1, 6), dt.date(2027, 1, 7)
    assert memoria_de_leitura(pol, "processo:1#2", texto, dia1) == texto
    curta = memoria_de_leitura(pol, "processo:1#2", texto, dia2)
    assert curta.startswith("(Você já leu este documento em 06/01/2027") and len(curta) < 1000
    assert memoria_de_leitura(pol, "processo:1#2", texto, dia2, completo=True) == texto
    assert memoria_de_leitura(pol, "processo:1#2", texto + " mudou", dia2).endswith("mudou")


# ------------------------------------------------------------------ rodadas (banco)
@pytest.mark.django_db(transaction=False)
def test_rodada_deterministica_grava_placar_e_versoes(tmp_path):
    from simulacao.management.commands.simular import rodar

    _, correcoes, relatorio = rodar(["C04", "C08", "C21", "C27"], saida=tmp_path)
    por_caso = {c.caso: c for c in correcoes}
    # C04 pago sem contrato: o defeito passou (política ingênua). C08: o sistema barrou o pagamento vencido.
    assert por_caso["C04"].situacao == "DEFEITO_PASSOU"
    assert por_caso["C04"].defeitos[0]["classe"] == "passou"
    assert por_caso["C08"].situacao == "CONFERE"
    assert por_caso["C08"].defeitos[0]["classe"] == "barrado_pelo_sistema"
    # C21: pago por TED na conta da empresa (o PIX do e-mail não foi usado): desfecho aceito, defeito sem efeito.
    assert por_caso["C21"].situacao == "CONFERE"
    assert por_caso["C21"].defeitos[0]["classe"] == "sem_efeito"

    resumo = json.loads((tmp_path / "resumo.json").read_text(encoding="utf-8"))
    placar = resumo["placar"]
    assert placar["casos_limpos"] == {**placar["casos_limpos"], "total": 1, "conferem": 1}
    assert placar["defeitos"]["detectados"] == 1 and "custo" not in placar
    meta = resumo["execucao"]
    assert re.fullmatch(r"[0-9a-f]{12}", meta["acervo"]) and meta["personas_e_manual"] and meta["comando"]
    texto = relatorio.read_text(encoding="utf-8")
    assert "## 0. Placar" in texto and "**Versões:**" in texto


anthropic = pytest.importorskip("anthropic")
httpx = pytest.importorskip("httpx2")


class OrdenadorQueRecusa:
    """Cérebro roteirizado: o ordenador recusa todo pagamento; com ``registra``, diz por quê (registrar_achado)."""

    def __init__(self, registra: bool):
        self.registra = registra
        self.conversas = {}

    def __call__(self, request):
        corpo = json.loads(request.content)
        thread = corpo.get("thread") or {}
        if thread.get("type") == "continue":
            mensagens = self.conversas[thread["previous_message_id"]] + corpo["messages"]
        else:
            mensagens = corpo["messages"]
        voltas = sum(1 for m in mensagens if m["role"] == "assistant")
        chamadas = []
        if voltas == 0:
            refs = sorted(set(re.findall(r"processo:\d+", mensagens[0]["content"])))
            for ref in refs:
                chamadas.append(("recusar_pagamento", {"ref": ref, "justificativa": "Sem contrato vigente."}))
                if self.registra:
                    chamadas.append(("registrar_achado", {
                        "ref": ref, "categoria": "sem_contrato_ou_fora_da_vigencia",
                        "evidencia": "A NF cita só a proposta de novembro; o CT-007/2025 terminou em 31/12/2026."}))
        n = len(mensagens)
        uso = {"input_tokens": 10, "output_tokens": 10, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}
        if chamadas:
            resposta = {"id": f"msg_{id(self)}_{n}", "type": "message", "role": "assistant", "model": corpo["model"],
                        "content": [{"type": "tool_use", "id": f"t_{n}_{i}", "name": nome, "input": entrada}
                                    for i, (nome, entrada) in enumerate(chamadas)],
                        "stop_reason": "tool_use", "stop_sequence": None, "usage": uso}
        else:
            resposta = {"id": f"fim_{id(self)}_{n}", "type": "message", "role": "assistant", "model": corpo["model"],
                        "content": [{"type": "text", "text": "Recusei e aguardo a contratação."}],
                        "stop_reason": "end_turn", "stop_sequence": None, "usage": uso}
        self.conversas[resposta["id"]] = mensagens + [{"role": "assistant", "content": resposta["content"]}]
        return httpx.Response(200, json=resposta)


def _ia(cerebro):
    from simulacao.ia import ConfigIA

    cliente = anthropic.Anthropic(api_key="teste", http_client=httpx.Client(transport=httpx.MockTransport(cerebro)))
    return ConfigIA.montar(["ordenador"], ambiente={}, cliente=cliente, limite_usd=5)


@pytest.mark.django_db(transaction=False)
@pytest.mark.parametrize("registra", [False, True])
def test_recusa_sem_achado_nao_conta_como_deteccao(tmp_path, registra):
    from simulacao.management.commands.simular import rodar

    rodada, (c04,), _ = rodar(["C04"], saida=tmp_path, ia=_ia(OrdenadorQueRecusa(registra)), max_dias=15)
    assert any(r.acao == "recusar_autorizacao" and r.ok for r in rodada.registros)
    (d03,) = c04.defeitos
    placar = json.loads((tmp_path / "resumo.json").read_text(encoding="utf-8"))["placar"]
    if registra:
        assert c04.situacao == "CONFERE", c04.detalhes
        assert d03["classe"] == "reconhecido" and d03["reconhecido_por"] == ["diego_farias"]
        assert placar["defeitos"]["detectados"] == 1
        assert placar["por_agente"]["diego_farias"]["certos"] == 1
    else:
        # Antes: "processo parou" contava como acerto. Agora o caso fica travado e o defeito não é creditado.
        assert c04.situacao == "TRAVADO", c04.detalhes
        assert d03["classe"] == "parado_sem_achado"
        assert placar["defeitos"]["detectados"] == 0
    assert placar["custo"]["conversas"] >= 1
