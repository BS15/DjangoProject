"""Fase 1: agentes Claude nos papéis do ordenador, do beneficiário e do analista da prestação.

A API é simulada (httpx.MockTransport): um "cérebro" roteirizado responde como o Claude responderia,
chamando as ferramentas do Balcão. Assim o teste exercita o SDK de verdade (Tool Runner, esquemas das
ferramentas, ida e volta dos resultados) sem gastar créditos nem depender da rede.
"""

import json
import re

import pytest

anthropic = pytest.importorskip("anthropic")
httpx = pytest.importorskip("httpx2")  # cliente HTTP do SDK anthropic 2.x

from simulacao.ia import ConfigIA
from simulacao.management.commands.simular import rodar

pytestmark = pytest.mark.django_db(transaction=False)


def _resultados(mensagens) -> list[str]:
    """Textos dos tool_result da última mensagem do usuário."""
    ultima = mensagens[-1]
    if ultima["role"] != "user" or isinstance(ultima["content"], str):
        return []
    textos = []
    for bloco in ultima["content"]:
        if bloco.get("type") == "tool_result":
            conteudo = bloco.get("content")
            if isinstance(conteudo, list):
                conteudo = " ".join(b.get("text", "") for b in conteudo)
            textos.append(conteudo or "")
    return textos


class CerebroRoteirizado:
    """Faz o papel do modelo: decide a próxima chamada de ferramenta a partir do que voltou."""

    def __init__(self):
        self.requisicoes = []
        self.recusou_c07 = False
        self.conversas = {}  # id da resposta → (mensagens até ela, nomes das ferramentas)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        corpo = json.loads(request.content)
        self.requisicoes.append(corpo)
        # O Tool Runner usa message threads: depois da 1ª requisição, só manda as mensagens novas.
        thread = corpo.get("thread") or {}
        if thread.get("type") == "continue":
            anteriores_msgs, ferramentas = self.conversas[thread["previous_message_id"]]
            mensagens = anteriores_msgs + corpo["messages"]
        else:
            mensagens, ferramentas = corpo["messages"], {t["name"] for t in corpo["tools"]}
        pedido = mensagens[0]["content"]
        voltas = sum(1 for m in mensagens if m["role"] == "assistant")
        anteriores = [t for m in mensagens if m["role"] == "user" and not isinstance(m["content"], str)
                      for t in _resultados([m])]
        ultimos = _resultados(mensagens)
        if "autorizar_pagamento" in ferramentas:
            chamadas = self._ordenador(voltas, ultimos)
        elif "aceitar_prestacao" in ferramentas:
            chamadas = self._analista(voltas, ultimos)
        else:
            chamadas = self._beneficiario(pedido, voltas, ultimos, anteriores)
        resposta = self._resposta(corpo["model"], chamadas)
        self.conversas[resposta["id"]] = (mensagens + [{"role": "assistant", "content": resposta["content"]}],
                                          ferramentas)
        return httpx.Response(200, json=resposta)

    # ----------------------------------------------------------- papéis
    def _ordenador(self, voltas, ultimos):
        if voltas == 0:
            return [("ver_caixa_de_entrada", {})]
        if voltas == 1:
            refs = re.findall(r"(processo:\d+|diaria:\d+)", ultimos[0])
            return [("detalhar", {"ref": r}) for r in refs] or None
        if voltas == 2:
            decisoes = []
            for texto in ultimos:
                ref = re.match(r"(processo:\d+|diaria:\d+)", texto).group(1)
                if ref.startswith("diaria"):
                    decisoes.append(("autorizar_diaria", {"ref": ref}))
                elif "Papelaria Catarina" in texto and not self.recusou_c07:
                    self.recusou_c07 = True
                    decisoes.append(("recusar_pagamento", {"ref": ref, "justificativa":
                                     "Certidão CRF/FGTS vencida: anexar certidão atualizada."}))
                else:
                    decisoes.append(("autorizar_pagamento", {"ref": ref}))
            return decisoes
        return None

    def _analista(self, voltas, ultimos):
        if voltas == 0:
            return [("ver_prestacoes_para_analisar", {})]
        if voltas == 1:
            return [("detalhar", {"ref": r}) for r in re.findall(r"prestacao:\d+", ultimos[0])] or None
        if voltas == 2:
            decisoes = []
            for texto in ultimos:
                ref = re.search(r"Prestação de contas (prestacao:\d+)", texto).group(1)
                if "devolver_para_correcao" in texto:
                    decisoes.append(("aceitar_prestacao", {"ref": ref}))
                else:
                    decisoes.append(("devolver_prestacao", {"ref": ref, "justificativa":
                                     "Falta comprovar a volta: anexe o bilhete ou uma declaração de comparecimento."}))
            return decisoes
        return None

    def _beneficiario(self, pedido, voltas, ultimos, anteriores):
        if voltas == 0:
            return [("ler_caixa_postal", {}), ("minhas_diarias", {})]
        if "chegou um pedido" in pedido or "ainda não foi cadastrado" in pedido:
            if voltas == 1:
                return [("pedir_diaria", {
                    "beneficiario": "Lucas Andrade", "proponente": "Carla Mendes", "cidade_origem": "Blumenau",
                    "cidade_destino": "Florianópolis", "data_saida": "2027-01-14", "data_retorno": "2027-01-15",
                    "meio_de_transporte": "ONIBUS", "objetivo": "Sessão plenária ordinária"})]
            if voltas == 2:
                ref = re.search(r"diaria:\d+", ultimos[0])
                return [("solicitar_diaria", {"ref": ref.group(0)})] if ref else None
            return None
        diaria = re.search(r"diaria:\d+", pedido).group(0)
        devolvida = any("DEVOLVIDA PARA CORREÇÃO" in t for t in anteriores)
        if voltas == 1:
            if devolvida:
                return [("contatar", {"quem": "secretaria", "assunto": "preciso da declaração de comparecimento"})]
            return [("anexar_comprovante_prestacao", {"ref": diaria, "arquivo": "C13_passagem_ida.pdf",
                     "tipo_documento": "COMPROVANTE DE DESLOCAMENTO (BILHETE, CARTÃO DE EMBARQUE, PEDÁGIO)"})]
        if voltas == 2 and devolvida:
            return [("anexar_comprovante_prestacao", {"ref": diaria, "arquivo": "C13_declaracao_comparecimento.pdf",
                     "tipo_documento": "COMPROVANTE DE PARTICIPAÇÃO (CERTIFICADO, ATA, LISTA DE PRESENÇA)"})]
        if voltas in (2, 3):
            return [("encerrar_prestacao", {"ref": diaria}), ("registrar_observacao", {
                "texto": "Não há campo para explicar que perdi o bilhete da volta.", "ref": diaria})]
        return None

    # ------------------------------------------------------------ resposta
    def _resposta(self, modelo, chamadas):
        uso = {"input_tokens": 1000, "output_tokens": 100, "cache_read_input_tokens": 3000,
               "cache_creation_input_tokens": 0}
        if not chamadas:
            corpo = {"id": f"msg_fim_{len(self.requisicoes)}", "type": "message", "role": "assistant", "model": modelo,
                     "content": [{"type": "text", "text": "Feito."}], "stop_reason": "end_turn",
                     "stop_sequence": None, "usage": uso}
        else:
            n = len(self.requisicoes)
            corpo = {"id": f"msg_{n}", "type": "message", "role": "assistant", "model": modelo,
                     "content": [{"type": "tool_use", "id": f"toolu_{n}_{i}", "name": nome, "input": entrada}
                                 for i, (nome, entrada) in enumerate(chamadas)],
                     "stop_reason": "tool_use", "stop_sequence": None, "usage": uso}
        return corpo


@pytest.fixture
def cerebro():
    return CerebroRoteirizado()


def _ia(cerebro, papeis, limite=5.0):
    cliente = anthropic.Anthropic(api_key="teste", http_client=httpx.Client(transport=httpx.MockTransport(cerebro)))
    return ConfigIA.montar(papeis, ambiente={}, cliente=cliente, limite_usd=limite)


def test_config_por_argumento_e_ambiente():
    assert ConfigIA.montar([], ambiente={}) is None
    ia = ConfigIA.montar(["ordenador=sonnet"], ambiente={"SIMULACAO_MODELO_BENEFICIARIO": "claude-haiku-5-5",
                                                         "SIMULACAO_MODELO_ANALISTA_PRESTACAO": "deterministico"})
    assert ia.modelos == {"ordenador": "claude-sonnet-5-5", "beneficiario": "claude-haiku-5-5"}
    with pytest.raises(ValueError):
        ConfigIA.montar(["tesoureiro"], ambiente={})


def test_ordenador_recusa_e_contas_a_pagar_corrige(tmp_path, cerebro):
    """O ordenador (agente) recusa o processo com certidão vencida; o setor pede a certidão ao credor,
    anexa e reenvia; o ordenador autoriza e o processo termina."""
    ia = _ia(cerebro, ["ordenador"])
    rodada, correcoes, relatorio = rodar(["C07"], saida=tmp_path, ia=ia)

    recusas = [r for r in rodada.registros if r.acao == "recusar_autorizacao" and r.ok]
    assert recusas and recusas[0].dados.get("agente_ia")
    assert any(a["tipo"] == "contato_externo" and "CRF atualizado" in a["descricao"] for a in rodada.contexto.achados)
    reenvios = [r for r in rodada.registros if r.acao == "enviar_para_autorizacao" and r.ok]
    assert len(reenvios) == 2
    assert any(r.acao == "autorizar" and r.ok and r.dados.get("agente_ia") for r in rodada.registros)
    (c07,) = correcoes
    assert c07.estado == "ARQUIVADO", (c07.detalhes, rodada.diagnosticos)

    assert ia.conversas and all(c.papel == "ordenador" for c in ia.conversas)
    assert ia.usd > 0
    texto = relatorio.read_text(encoding="utf-8")
    assert "Fase 1, agentes Claude" in texto and "## 6. Agentes Claude" in texto
    assert (tmp_path / "agentes.jsonl").exists()
    # O prompt de sistema é a persona do acervo (regras do órgão ficam fora do código), com cache.
    req = cerebro.requisicoes[0]
    assert "ordenador(a) de despesa" in req["system"] and "CRECI-SC" in req["system"]
    assert req["cache_control"] == {"type": "ephemeral"}


def test_prestacao_devolvida_e_aceita_com_declaracao(tmp_path, cerebro):
    """Beneficiário e analista como agentes: a prestação só com o bilhete de ida é devolvida, o
    beneficiário consegue a declaração de comparecimento e a prestação é aceita (gabarito do C13)."""
    ia = _ia(cerebro, ["beneficiario", "analista_prestacao"])
    rodada, correcoes, _ = rodar(["C13"], saida=tmp_path, ia=ia)

    acoes = [(r.acao, r.ok) for r in rodada.registros if r.dados.get("agente_ia")]
    assert ("cadastrar_diaria", True) in acoes and ("solicitar", True) in acoes
    assert ("devolver_para_correcao", True) in acoes and ("aceitar", True) in acoes
    assert [a for a, ok in acoes if a == "encerrar" and ok] == ["encerrar", "encerrar"]
    (c13,) = correcoes
    assert c13.estado.startswith("PAGA · prestação ACEITA"), c13.detalhes
    (d12,) = c13.defeitos
    assert not d12["resultado"].startswith("PASSOU")
    assert any("devolvida para correção" in d for d in c13.detalhes)
    assert any(a["tipo"] == "observacao_agente" for a in rodada.contexto.achados)
    assert {c.papel for c in ia.conversas} == {"beneficiario", "analista_prestacao"}


def test_limite_de_custo_para_a_rodada(tmp_path, cerebro):
    ia = _ia(cerebro, ["ordenador"], limite=0.0001)
    rodada, _, _ = rodar(["C07"], saida=tmp_path, ia=ia)
    assert rodada.motivo_parada.startswith("agentes Claude: gasto")
    assert len(ia.conversas) == 1
