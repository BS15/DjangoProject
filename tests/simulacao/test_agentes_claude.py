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

from simulacao.ia import ConfigIA, chave_api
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


def _ia(cerebro, papeis, limite=5.0, ao_esgotar="parar"):
    cliente = anthropic.Anthropic(api_key="teste", http_client=httpx.Client(transport=httpx.MockTransport(cerebro)))
    return ConfigIA.montar(papeis, ambiente={}, cliente=cliente, limite_usd=limite, ao_esgotar=ao_esgotar)


def test_chave_alternativa_quando_anthropic_api_key_falta(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("SIMULACAO_ANTHROPIC_API_KEY", raising=False)
    assert chave_api() is None
    monkeypatch.setenv("SIMULACAO_ANTHROPIC_API_KEY", "alternativa")
    assert chave_api() == "alternativa"
    monkeypatch.setenv("ANTHROPIC_API_KEY", "principal")
    assert chave_api() == "principal"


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
    (sistema,) = req["system"]
    assert "ordenador(a) de despesa" in sistema["text"] and "CRECI-SC" in sistema["text"]
    # Ponto explícito no fim de ferramentas + persona (lido entre conversas) e cache automático da conversa.
    assert sistema["cache_control"] == {"type": "ephemeral"}
    assert req["cache_control"] == {"type": "ephemeral"}
    assert req["output_config"] == {"effort": "medium"}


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
    ia.pular_sem_novidade = False  # o roteiro não decide: sem isso o 2º expediente nem chamaria o agente
    rodada, _, _ = rodar(["C07"], saida=tmp_path, ia=ia)
    assert rodada.motivo_parada.startswith("agentes Claude: gasto")
    assert len(ia.conversas) == 1


def test_api_sem_credito_para_a_rodada_com_relatorio_parcial(tmp_path):
    """Conta sem crédito (400 da API): a mesa para e escreve o relatório, em vez de derrubar o comando."""

    def sem_credito(request):
        return httpx.Response(400, json={"type": "error", "error": {
            "type": "invalid_request_error", "message": "Your credit balance is too low to access the Anthropic API."}})

    cliente = anthropic.Anthropic(api_key="teste", max_retries=0,
                                  http_client=httpx.Client(transport=httpx.MockTransport(sem_credito)))
    ia = ConfigIA.montar(["ordenador"], ambiente={}, cliente=cliente, limite_usd=5)
    rodada, _, caminho = rodar(["C07"], saida=tmp_path, ia=ia)
    assert rodada.motivo_parada.startswith("agentes Claude: a API falhou (HTTP 400: Your credit balance")
    assert ia.conversas[0].parada.startswith("erro da API: HTTP 400")
    assert caminho.exists()


# --------------------------------------------------------------------------- todos os setores
class CerebroDosSetores(CerebroRoteirizado):
    """Faz todos os papéis. Lê o acervo e o banco (como a pessoa leria os PDFs e as telas) para preencher as
    ferramentas; o que importa aqui é que cada ferramenta funcione pela tela, de ponta a ponta."""

    def __init__(self):
        super().__init__()
        from simulacao.carga import Acervo

        self.acervo = Acervo.carregar()
        self.fila = {}  # id da primeira resposta da conversa → chamadas pendentes
        self.conversa_de = {}

    def __call__(self, request):
        corpo = json.loads(request.content)
        thread = corpo.get("thread") or {}
        self._conversa = self.conversa_de.get(thread.get("previous_message_id"), f"c{len(self.requisicoes)}")
        resposta = super().__call__(request)
        self.conversa_de[json.loads(resposta.content)["id"]] = self._conversa
        return resposta

    def _caso_por_titulo(self, texto):
        return next((c for c in self.acervo.casos.values() if c.titulo in texto), None)

    # ---------------------------------------------------------------- papéis
    def _ordenador(self, voltas, ultimos):
        return super()._ordenador(voltas, ultimos)

    def _beneficiario(self, pedido, voltas, ultimos, anteriores):
        caso = self._caso_por_titulo(pedido)
        if caso is not None:  # pedido de diária
            p = caso.dados["pedido"]
            t = p["trechos"]
            meios = self.acervo.parametros["diarias"]["meios_de_transporte"]
            if voltas == 0:
                return [("pedir_diaria", {
                    "beneficiario": self.acervo.pessoas[caso.dados["beneficiario"]]["nome"],
                    "proponente": self.acervo.pessoas[p["proponente"]]["nome"],
                    "cidade_origem": t[0]["origem"], "cidade_destino": t[0]["destino"],
                    "data_saida": str(t[0]["data"]), "data_retorno": str(t[-1]["data"]),
                    "meio_de_transporte": meios[t[0]["meio"]]["nome"], "objetivo": p["motivo"]})]
            ref = next((m.group(0) for r in ultimos for m in [re.search(r"diaria:\d+", r)] if m), None)
            if voltas == 1 and ref:
                chamadas = []
                if meios[t[0]["meio"]].get("gera_reembolso"):
                    chamadas.append(("pedir_reembolso_combustivel", {"ref": ref, "trechos": [
                        {"origem": x["origem"], "destino": x["destino"], "data": str(x["data"])} for x in t]}))
                return chamadas + [("solicitar_diaria", {"ref": ref})]
            return None
        diaria = re.search(r"diaria:\d+", pedido).group(0)
        from simulacao.balcao_verbas import objeto_da_ref

        caso = self.acervo.casos[next(c for c in self.acervo.casos
                                      if self.acervo.casos[c].dados.get("beneficiario")
                                      and objeto_da_ref(diaria).beneficiario.nome
                                      == self.acervo.pessoas[self.acervo.casos[c].dados["beneficiario"]]["nome"])]
        mapa = self.acervo.parametros["diarias"]["tipos_documento_prestacao"]
        if voltas == 0:
            return [("anexar_comprovante_prestacao", {"ref": diaria, "arquivo": d["arquivo"],
                                                      "tipo_documento": mapa[d["modelo"]]})
                    for d in caso.dados["depois_da_viagem"]["documentos"]]
        if voltas == 1:
            return [("encerrar_prestacao", {"ref": diaria})]
        return None

    def _contas_a_pagar(self, pedido, voltas, ultimos):
        from apps.pagamentos.domain_models import Processo

        fila = self.fila.setdefault(self._conversa, [])
        if voltas == 0:
            for linha in pedido.splitlines():
                fila.extend(self._acao_da_linha(linha))
        for texto in ultimos:  # encadeamentos: processo criado → anexos → nota fiscal
            m = re.match(r"criar_processo (processo:(\d+)) \| OK", texto)
            if m:
                caso = self.acervo.casos[Processo.objects.get(pk=int(m.group(2))).detalhamento.split("]")[0][1:]]
                tipos = self.acervo.parametros["tipos_documento_por_modelo"]
                fila.extend(("anexar_documento_recebido", {"ref": m.group(1), "arquivo": d.arquivo,
                                                           "tipo_documento": tipos[d.modelo]})
                            for d in caso.documentos if d.modelo in tipos)
                fila.append(("__nota__", {"ref": m.group(1), "caso": caso.id}))
        lote = []
        while fila and fila[0][0] != "__nota__":
            lote.append(fila.pop(0))
        if not lote and fila:
            lote = [self._nota(**fila.pop(0)[1])]
        return lote or None

    def _acao_da_linha(self, linha):
        from apps.pagamentos.domain_models import Processo
        from apps.verbas_indenizatorias.models import ReembolsoCombustivel

        m = re.search(r"expediente:(C\d+) chegou", linha)
        if m:
            caso = self.acervo.casos[m.group(1)]
            fiscal = next(d for d in caso.documentos if d.modelo in self.acervo.parametros["modelos_fiscais"])
            boleto = next((d for d in caso.documentos if d.modelo == "Boleto bancário"), None)
            formas = self.acervo.parametros["formas_pagamento"]
            return [("cadastrar_processo", {
                "expediente": f"expediente:{caso.id}", "credor": fiscal.campos["emitente"]["cnpj"],
                "tipo_pagamento": caso.tipo_pagamento, "forma_pagamento": formas["boleto" if boleto else "ted"],
                "data_vencimento": str((boleto or fiscal).campos["vencimento"]),
                "detalhamento": f"[{caso.id}] {caso.titulo}"})]
        m = re.match(r"- (processo:(\d+)): .*\((.*)\)$", linha)
        if m:
            ref, acoes = m.group(1), m.group(3)
            if "empenhar" in acoes:
                return [("empenhar", {"ref": ref})]
            if "registrar_comprovante" in acoes:
                valor = Processo.objects.get(pk=int(m.group(2))).valor_liquido
                return [("registrar_comprovante", {"ref": ref, "valor_pago": str(valor)})]
            for etapa in ("avancar_para_pagamento", "enviar_para_autorizacao", "lancar", "conferir", "arquivar"):
                if etapa in acoes:
                    return [("executar_etapa", {"ref": ref, "etapa": etapa})]
            return []
        m = re.match(r"- (reembolso:(\d+)): informar", linha)
        if m:
            r = ReembolsoCombustivel.objects.get(pk=int(m.group(2)))
            trecho = r.trechos.order_by("ordem").first()
            km = sum(self.acervo.parametros["distancias_rodoviarias_km"][
                next(k for k in self.acervo.parametros["distancias_rodoviarias_km"]
                     if set(k.split("-")) == {t.origem, t.destino})] for t in r.trechos.all())
            preco = self.acervo.parametros["combustivel"]["preco_medio_gasolina_sc"][trecho.data.strftime("%Y-%m")]
            return [("informar_calculo_reembolso", {"ref": m.group(1), "distancia_km": str(km),
                                                    "preco_litro": str(preco)})]
        m = re.match(r"- ((?:diaria|reembolso):\d+): (revisar|agrupar)", linha)
        if m:
            return [("revisar_verba" if m.group(2) == "revisar" else "agrupar_verba", {"ref": m.group(1)})]
        m = re.match(r"- (prestacao:\d+):", linha)
        if m:
            return [("aceitar_prestacao", {"ref": m.group(1)})]
        m = re.match(r"- (prestacao_suprimento:(\d+)):", linha)
        if m:
            return self._prestacao_suprimento(m.group(1), int(m.group(2)))
        return []

    def _prestacao_suprimento(self, ref, pk):
        """Como o analista do gabarito do C14: glosa o que não pode ser aceito (hotel = diária; cadeira = material
        permanente; cupom no CPF do suprido), devolve pedindo o recolhimento e aprova o reenvio."""
        from apps.suprimentos.models import PrestacaoContasSuprimento

        prestacao = PrestacaoContasSuprimento.objects.get(pk=pk)
        despesas = list(prestacao.suprimento.despesas.all())
        no_cpf = {str(d["campos"]["numero"]) for c in self.acervo.casos.values()
                  for d in c.dados.get("despesas_do_suprido", []) if "CPF" in str(d["campos"].get("consumidor", ""))}
        irregulares = [d for d in despesas if not d.glosada and (
            d.alertas_revisao or "Hospedagem" in d.detalhamento or "Cadeira" in d.detalhamento
            or d.nota_fiscal in no_cpf)]
        leituras = [("ver_prestacao_suprimento", {"ref": ref})] + [
            ("ler_comprovante_despesa", {"ref": ref, "nota_fiscal": d.nota_fiscal}) for d in despesas]
        if not irregulares and prestacao.valor_a_comprovar == 0:
            return leituras + [("aprovar_prestacao_suprimento", {"ref": ref})]
        glosas = [("glosar_despesa", {"ref": ref, "nota_fiscal": d.nota_fiscal,
                                      "motivo": f"Não aceita no suprimento ({d.estabelecimento})"}) for d in irregulares]
        return leituras + glosas + [("devolver_prestacao_suprimento", {
            "ref": ref, "motivo": "Despesas glosadas: recolha o valor glosado e anexe o comprovante complementar."})]

    def _nota(self, ref, caso):
        from apps.pagamentos.domain_models import Processo

        caso = self.acervo.casos[caso]
        fiscal = next(d for d in caso.documentos if d.modelo in self.acervo.parametros["modelos_fiscais"])
        processo = Processo.objects.get(pk=int(ref.split(":")[1]))
        doc = next(d for d in processo.documentos.all() if fiscal.arquivo.rsplit(".", 1)[0] in d.arquivo.name)
        c = fiscal.campos
        contrato = self.acervo.contratos.get(caso.dados.get("contrato") or "", {})
        return ("registrar_nota_fiscal", {
            "ref": ref, "documento": doc.pk, "numero": str(c["numero"]), "serie": str(c.get("serie", "")),
            "data_emissao": str(c["data_emissao"]), "valor_bruto": str(c.get("valor_servicos") or c.get("valor_total")),
            "fiscal": self.acervo.pessoas[contrato["fiscal"]]["nome"] if contrato.get("fiscal") else "",
            "municipio_prestacao": c.get("municipio_prestacao", ""),
            "retencoes": [{"imposto": k, "valor": str(v)} for k, v in (c.get("retencoes") or {}).items()]})

    def _setor(self, ferramentas, pedido, voltas, ultimos):
        if "cadastrar_processo" in ferramentas:
            return self._contas_a_pagar(pedido, voltas, ultimos)
        if "atestar_nota" in ferramentas:
            if voltas == 0:
                return [("ver_notas_a_atestar", {})]
            if voltas == 1:
                return [("atestar_nota", {"ref": m.group(1), "numero_nota": m.group(2)})
                        for m in re.finditer(r"(processo:\d+): NF (\S+)", ultimos[0])] or None
            return None
        if "contabilizar" in ferramentas:
            if voltas == 0:
                return [("contabilizar", {"ref": r}) for r in re.findall(r"processo:\d+", pedido)]
            return None
        if "autorizar_diaria" in ferramentas and "autorizar_pagamento" not in ferramentas:  # proponente
            if voltas == 0:
                return [("autorizar_diaria", {"ref": r}) for r in re.findall(r"diaria:\d+", pedido)]
            return None
        if "aprovar_no_conselho" in ferramentas:
            if voltas == 0:
                return [("aprovar_no_conselho", {"refs": re.findall(r"processo:\d+", pedido)})]
            return None
        return False


def _despachar(self, request):
    """CerebroDosSetores: escolhe o papel pelas ferramentas oferecidas (mesmo despacho do pai, com mais papéis)."""
    corpo = json.loads(request.content)
    thread = corpo.get("thread") or {}
    self._conversa = self.conversa_de.get(thread.get("previous_message_id"), f"c{len(self.requisicoes)}")
    self.requisicoes.append(corpo)
    if thread.get("type") == "continue":
        anteriores_msgs, ferramentas = self.conversas[thread["previous_message_id"]]
        mensagens = anteriores_msgs + corpo["messages"]
    else:
        mensagens, ferramentas = corpo["messages"], {t["name"] for t in corpo["tools"]}
    pedido = mensagens[0]["content"]
    voltas = sum(1 for m in mensagens if m["role"] == "assistant")
    ultimos = _resultados(mensagens)
    chamadas = self._setor(ferramentas, pedido, voltas, ultimos)
    if chamadas is False:
        if "autorizar_pagamento" in ferramentas:
            chamadas = self._ordenador(voltas, ultimos)
        elif "aceitar_prestacao" in ferramentas:
            chamadas = self._analista(voltas, ultimos)
        else:
            chamadas = self._beneficiario(pedido, voltas, ultimos, [])
    resposta = self._resposta(corpo["model"], chamadas)
    self.conversas[resposta["id"]] = (mensagens + [{"role": "assistant", "content": resposta["content"]}],
                                      ferramentas)
    self.conversa_de[resposta["id"]] = self._conversa
    return httpx.Response(200, json=resposta)


CerebroDosSetores.__call__ = _despachar


def test_todos_os_setores_com_agentes_processo_e_diaria_de_ponta_a_ponta(tmp_path):
    """Com --agente todos, um processo de contas fixas (C01) e uma diária com reembolso de combustível e
    prestação de contas (C09) vão do expediente ao fim só com os setores decidindo pelas ferramentas."""
    cerebro = CerebroDosSetores()
    ia = _ia(cerebro, ["todos", "operador_retencoes=deterministico"], limite=50)
    rodada, correcoes, _ = rodar(["C01", "C09"], saida=tmp_path, ia=ia)
    por_caso = {c.caso: c for c in correcoes}

    assert por_caso["C01"].estado == "ARQUIVADO", (por_caso["C01"].detalhes, rodada.diagnosticos)
    assert por_caso["C01"].situacao == "CONFERE", por_caso["C01"].detalhes
    assert por_caso["C09"].estado == "PAGA · prestação ACEITA · reembolso PAGA", (
        por_caso["C09"].detalhes, rodada.diagnosticos)
    papeis = {c.papel for c in ia.conversas}
    assert papeis >= {"contas_a_pagar", "fiscal", "ordenador", "contador", "conselheiro", "beneficiario"}
    feitas = {(r.agente, r.acao) for r in rodada.registros if r.ok and r.dados.get("agente_ia")}
    assert ("elisa_souza", "criar_processo") in feitas
    assert ("isabel_costa", "atestar_nota") in feitas
    assert ("gabriela_rocha", "contabilizar") in feitas
    assert ("hugo_martins", "aprovar_conselho") in feitas
    assert ("ana_ribeiro", "cadastrar_diaria") in feitas
    # Segregação de funções (ligada na configuração do CRECI-SC): quem lançou e pagou não confere; o
    # supervisor (determinístico) confere. Fora isso, nenhuma ação desses casos foi determinística.
    assert ("fabio_lima", "conferir") in {(r.agente, r.acao) for r in rodada.registros if r.ok}
    assert ("elisa_souza", "conferir") not in {(r.agente, r.acao) for r in rodada.registros}
    assert all(r.dados.get("agente_ia") for r in rodada.registros
               if r.ok and r.caso in ("C01", "C09") and r.papel != "conferente")


def test_analista_glosa_suprimento_e_aprova_depois_do_comprovante_complementar(tmp_path):
    """C14 com o contas a pagar como agente (o sistema avisa, o analista decide; depois do envio o suprido não
    mexe nas despesas): a revisão mostra os avisos e o PDF de cada despesa, o analista glosa hotel, cadeira e o
    cupom no CPF e devolve; o suprido recolhe a diferença e reenvia com o comprovante complementar; o analista
    aprova só o posto."""
    cerebro = CerebroDosSetores()
    ia = _ia(cerebro, ["contas_a_pagar"], limite=50)
    rodada, correcoes, _ = rodar(["C14"], saida=tmp_path, ia=ia)

    acoes = [(r.acao, r.ok) for r in rodada.registros]
    assert [a for a, ok in acoes if a == "glosar_despesa" and ok] == ["glosar_despesa"] * 3, rodada.diagnosticos
    assert ("devolver_para_correcao", True) in acoes
    assert ("aprovar", True) in acoes
    assert not any(a == "lancar_despesa" and r.dia > "2027-02-04" for (a, _), r in zip(acoes, rodada.registros))
    vistos = [t for c in cerebro.requisicoes for m in c["messages"] if m["role"] == "user"
              and not isinstance(m["content"], str) for t in _resultados([m])]
    # Limite do manual (R$ 1.250,00): a cadeira (R$ 1.150,00) não passa dele; é glosada por ser material permanente.
    assert any("Cadeira de escritório" in t for t in vistos)
    assert not any("acima do limite por despesa" in t for t in vistos)
    assert any("CPF 787.789.328-07" in t for t in vistos)  # o cupom do mercado, lido no PDF
    (c14,) = correcoes
    assert "processo conferido antes da prestação aprovada" not in c14.detalhes, c14.detalhes
    assert [r.dados["saldo_devolvido"] for r in rodada.registros if r.acao == "enviar" and r.ok] == [
        "32.60", "1717.40"]  # o saldo no envio; no reenvio, o complementar das glosas
    assert any("despesas aceitas R$ 250.00" in d for d in c14.detalhes), c14.detalhes
    assert any("saldo devolvido R$ 1750.00" in d for d in c14.detalhes), c14.detalhes
