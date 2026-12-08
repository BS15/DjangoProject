"""Custo das rodadas com agentes Claude: modelo e esforço por papel, cache do prefixo fixo, expedientes ociosos
pulados e escolha dos casos a rodar."""

from __future__ import annotations

import json

import pytest

anthropic = pytest.importorskip("anthropic")
httpx = pytest.importorskip("httpx2")  # cliente HTTP do SDK anthropic 2.x

from simulacao.carga import Acervo
from simulacao.ia import MODELOS_POR_PAPEL, TODOS, ConfigIA
from simulacao.management.commands.simular import casos_a_rodar, rodar

pytestmark = pytest.mark.django_db(transaction=False)


# --------------------------------------------------------------------------- modelo e esforço por papel
def test_todos_usa_o_modelo_de_cada_papel():
    ia = ConfigIA.montar(["todos"], ambiente={})
    assert ia.modelos == {p: MODELOS_POR_PAPEL[p] for p in TODOS}
    # Opus só para quem decide; os papéis de rotina vão para modelos mais baratos.
    assert {p for p, m in ia.modelos.items() if m == "claude-opus-5-5"} == {"contas_a_pagar", "ordenador", "contador"}
    assert ia.modelos["proponente"] == "claude-haiku-5-5"
    assert ia.esforcos["proponente"] == "low" and ia.esforcos["contas_a_pagar"] == "medium"


def test_todos_com_modelo_e_ambiente_mandam_no_padrao():
    assert set(ConfigIA.montar(["todos=opus"], ambiente={}).modelos.values()) == {"claude-opus-5-5"}
    ia = ConfigIA.montar(["todos", "fiscal=haiku"], ambiente={"SIMULACAO_MODELO_BENEFICIARIO": "opus",
                                                              "SIMULACAO_ESFORCO_CONTADOR": "high"},
                         esforcos=["contas_a_pagar=low"])
    assert ia.modelos["beneficiario"] == "claude-opus-5-5"  # o ambiente vence o padrão do papel
    assert ia.modelos["fiscal"] == "claude-haiku-5-5"  # o argumento vence tudo
    assert ia.esforcos["contador"] == "high" and ia.esforcos["contas_a_pagar"] == "low"
    # Papel sem modelo no argumento usa o padrão dele (antes: sempre Opus).
    assert ConfigIA.montar(["proponente"], ambiente={}).modelos == {"proponente": "claude-haiku-5-5"}
    assert set(ConfigIA.montar(["todos"], ambiente={}, esforcos=["todos=high"]).esforcos.values()) == {"high"}
    with pytest.raises(ValueError, match="Esforço inválido"):
        ConfigIA.montar(["ordenador"], ambiente={}, esforcos=["ordenador=altissimo"])


# --------------------------------------------------------------------------- expedientes ociosos
class AgenteIndeciso:
    """Responde sem usar ferramenta nenhuma: o agente olha a fila e não decide."""

    def __init__(self):
        self.requisicoes = []

    def __call__(self, request):
        corpo = json.loads(request.content)
        self.requisicoes.append(corpo)
        return httpx.Response(200, json={
            "id": f"msg_{len(self.requisicoes)}", "type": "message", "role": "assistant", "model": corpo["model"],
            "content": [{"type": "text", "text": "Vou aguardar."}], "stop_reason": "end_turn", "stop_sequence": None,
            "usage": {"input_tokens": 100, "output_tokens": 10, "cache_read_input_tokens": 0,
                      "cache_creation_input_tokens": 0}})


def _ia(transporte, **opcoes):
    cliente = anthropic.Anthropic(api_key="teste", http_client=httpx.Client(transport=httpx.MockTransport(transporte)))
    return ConfigIA.montar(["ordenador"], ambiente={}, cliente=cliente, limite_usd=5, **opcoes)


def test_agente_nao_e_chamado_de_novo_sem_novidade(tmp_path):
    """O ordenador olhou o C07 e não decidiu: no dia seguinte nada mudou, então não há nova conversa."""
    transporte = AgenteIndeciso()
    ia = _ia(transporte)
    rodar(["C07"], saida=tmp_path, ia=ia)
    assert len(ia.conversas) == 1
    assert ia.puladas and ia.puladas[0][1:] == ("ordenador", ia.conversas[0].agente)
    # A persona vai com ponto de cache explícito (reuso entre conversas) e o esforço do papel.
    req = transporte.requisicoes[0]
    assert req["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert req["output_config"] == {"effort": "medium"}
    resumo = json.loads((tmp_path / "resumo.json").read_text(encoding="utf-8"))
    assert resumo["agentes"]["expedientes_pulados"] == len(ia.puladas)


def test_chamar_sem_novidade_mantem_o_comportamento_antigo(tmp_path):
    ia = _ia(AgenteIndeciso(), pular_sem_novidade=False)
    rodar(["C07"], saida=tmp_path, ia=ia)
    assert len(ia.conversas) == 2  # MAX_CONVERSAS_SEM_DECISAO
    assert not ia.puladas


# --------------------------------------------------------------------------- casos a rodar
def test_casos_por_fluxo_e_repetindo_os_que_nao_conferiram(tmp_path):
    acervo = Acervo.carregar()
    assert casos_a_rodar(acervo) is None
    so_verbas = casos_a_rodar(acervo, fluxos=["diaria"])
    assert so_verbas and all(acervo.casos[i].fluxo == "verbas" for i in so_verbas)
    assert casos_a_rodar(acervo, ["C01", "C09"], fluxos=["processo"]) == ["C01"]

    (tmp_path / "resumo.json").write_text(json.dumps({"correcoes": [
        {"caso": "C01", "situacao": "CONFERE"}, {"caso": "C02", "situacao": "DEFEITO_PASSOU"},
        {"caso": "C09", "situacao": "TRAVADO"}]}), encoding="utf-8")
    assert casos_a_rodar(acervo, repetir_de=tmp_path) == ["C02", "C09"]
    assert casos_a_rodar(acervo, ["C03"], repetir_de=tmp_path, fluxos=["processo"]) == ["C03", "C02"]
    with pytest.raises(ValueError):
        casos_a_rodar(acervo, fluxos=["jeton"])
