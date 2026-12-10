"""Modo híbrido: IA só nos papéis que deveriam perceber os defeitos (--agente auto) e, ao atingir o teto de custo,
políticas determinísticas até o fim da rodada (--ao-esgotar deterministico) em vez de parar no meio."""

from __future__ import annotations

import json

import pytest

anthropic = pytest.importorskip("anthropic")
httpx = pytest.importorskip("httpx2")

from simulacao.carga import Acervo
from simulacao.ia import ConfigIA, papeis_dos_defeitos
from simulacao.management.commands.simular import expandir_auto, rodar

pytestmark = pytest.mark.django_db(transaction=False)


class AgenteIndeciso:
    """Responde sem ferramenta: olha a fila e não decide (o caso só anda se a política determinística assumir)."""

    def __init__(self):
        self.requisicoes = 0

    def __call__(self, request):
        corpo = json.loads(request.content)
        self.requisicoes += 1
        return httpx.Response(200, json={
            "id": f"msg_{self.requisicoes}", "type": "message", "role": "assistant", "model": corpo["model"],
            "content": [{"type": "text", "text": "Vou aguardar."}], "stop_reason": "end_turn", "stop_sequence": None,
            "usage": {"input_tokens": 1000, "output_tokens": 1000, "cache_read_input_tokens": 0,
                      "cache_creation_input_tokens": 0}})


def _ia(papeis, limite, ao_esgotar="deterministico"):
    cliente = anthropic.Anthropic(api_key="teste",
                                  http_client=httpx.Client(transport=httpx.MockTransport(AgenteIndeciso())))
    return ConfigIA.montar(papeis, ambiente={}, cliente=cliente, limite_usd=limite, ao_esgotar=ao_esgotar)


def test_agente_auto_liga_so_quem_deveria_perceber_os_defeitos():
    acervo = Acervo.carregar()
    papeis = papeis_dos_defeitos(acervo, ["C04"])  # D03: fiscal, contas a pagar, ordenador
    assert set(papeis) == {"fiscal", "contas_a_pagar", "ordenador"}
    assert set(papeis_dos_defeitos(acervo, ["C13"])) == {"contas_a_pagar"}
    assert expandir_auto(["auto", "conselheiro=haiku"], acervo, ["C04"])[-1] == "conselheiro=haiku"
    # Modelo explícito de um papel que o auto também liga: o explícito vem depois e prevalece.
    assert expandir_auto(["auto", "contas_a_pagar=sonnet"], acervo, ["C04"])[-1] == "contas_a_pagar=sonnet"
    assert expandir_auto(["ordenador"], acervo, ["C01"]) == ["ordenador"]
    with pytest.raises(ValueError, match="nenhum defeito"):
        expandir_auto(["auto"], acervo, ["C01", "C27"])
    with pytest.raises(ValueError, match="ao-esgotar"):
        ConfigIA.montar(["ordenador"], ambiente={}, ao_esgotar="continuar")


def test_teto_atingido_volta_ao_deterministico_e_termina_a_rodada(tmp_path):
    # Uma conversa custa ~US$ 0,024 no Opus: o teto acaba na primeira e o ordenador volta à política.
    ia = _ia(["ordenador"], limite=0.01)
    rodada, (c01,), relatorio = rodar(["C01"], saida=tmp_path, ia=ia)
    assert len(ia.conversas) == 1 and ia.esgotado_em
    assert not rodada.motivo_parada.startswith("agentes Claude"), rodada.motivo_parada
    assert c01.estado == "ARQUIVADO", (c01.detalhes, rodada.diagnosticos)
    assert any(r.acao == "autorizar" and r.ok and not r.dados.get("agente_ia") for r in rodada.registros)
    resumo = json.loads((tmp_path / "resumo.json").read_text(encoding="utf-8"))
    assert resumo["agentes"]["teto_atingido_em"] == ia.esgotado_em
    assert "Teto de custo atingido em" in relatorio.read_text(encoding="utf-8")


def test_expediente_do_contas_a_pagar_volta_para_a_politica(tmp_path):
    """O agente recebeu o expediente e não cadastrou; com o teto atingido, a política o cadastra."""
    ia = _ia(["contas_a_pagar"], limite=0.01)
    rodada, (c01,), _ = rodar(["C01"], saida=tmp_path, ia=ia)
    assert ia.esgotado_em
    assert c01.estado == "ARQUIVADO", (c01.detalhes, rodada.diagnosticos)


def test_pedido_de_diaria_do_beneficiario_volta_para_a_politica(tmp_path):
    ia = _ia(["beneficiario"], limite=0.01)
    rodada, (c13,), _ = rodar(["C13"], saida=tmp_path, ia=ia)
    assert ia.esgotado_em
    assert c13.estado.startswith("PAGA"), (c13.detalhes, rodada.diagnosticos)


def test_parar_ainda_disponivel(tmp_path):
    ia = _ia(["ordenador"], limite=0.01, ao_esgotar="parar")
    ia.pular_sem_novidade = False
    rodada, _, _ = rodar(["C01"], saida=tmp_path, ia=ia)
    assert rodada.motivo_parada.startswith("agentes Claude: gasto")
