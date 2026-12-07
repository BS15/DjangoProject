"""Construção e validação estrutural de definições."""

import pytest

from commons.workflow.definicao import construir
from commons.workflow.excecoes import DefinicaoInvalida

from .conftest import definicao_bruta


def _erros(dados) -> list[str]:
    with pytest.raises(DefinicaoInvalida) as exc:
        construir(dados)
    return exc.value.erros


def _alterar(caminho_mudancas):
    dados = definicao_bruta()
    caminho_mudancas(dados)
    return dados


def test_definicao_padrao_e_valida():
    d = construir(definicao_bruta())
    assert d.nome == "pedido_teste" and d.versao == "1"
    assert d.estado_inicial.codigo == "rascunho"
    assert d.estados["aprovado"].selado and d.estados["aprovado"].bloqueio == "total"
    assert d.papeis["aprovador"].cargo_assinatura == "Presidente"
    assert [e.codigo for e in d.caminho_principal()] == ["rascunho", "em_conferencia", "conferido", "aprovado", "arquivado"]
    assert {t.codigo for t in d.transicoes_de("em_conferencia")} == {"conferir", "devolver", "aprovar_urgente", "cancelar"}


@pytest.mark.parametrize("mudanca, trecho", [
    (lambda d: d["transicoes"]["enviar"]["guardas"].append({"nao_existe": {}}), "guarda 'nao_existe' não registrada"),
    (lambda d: d["transicoes"]["enviar"]["guardas"].append({"campo_preenchido": {"camp": "x"}}), "parâmetro desconhecido 'camp'"),
    (lambda d: d["transicoes"]["enviar"]["guardas"].append({"campo_preenchido": {}}), "parâmetro obrigatório 'campo' ausente"),
    (lambda d: d["transicoes"]["enviar"].update(para="inexistente"), "estado de destino 'inexistente' não existe"),
    (lambda d: d["transicoes"]["enviar"].update(de="fantasma"), "estado de origem 'fantasma' não existe"),
    (lambda d: d["transicoes"]["enviar"].update(papel="tesoureiro"), "papel 'tesoureiro' não declarado"),
    (lambda d: d["transicoes"]["enviar"].pop("papel"), "'papel' é obrigatório"),
    (lambda d: d["transicoes"]["enviar"].update(quando=[{"inexistente": {}}]), "condição 'inexistente' não registrada"),
    (lambda d: d["transicoes"]["conferir"].update(efeitos=[{"sem_efeito": {}}]), "efeito 'sem_efeito' não registrada"),
    (lambda d: d["estados"]["em_conferencia"].update(inicial=True), "exatamente um estado inicial"),
    (lambda d: d["estados"]["conferido"].update(bloqueio="parcial"), "bloqueio 'parcial' inválido"),
    (lambda d: d["transicoes"]["aprovar"]["formulario"].append({"campo": "x", "tipo": "foto"}), "tipo de campo 'foto' inválido"),
    (lambda d: d["transicoes"]["aprovar"]["formulario"].append({"campo": "y", "tipo": "escolha"}), "precisa de 'opcoes'"),
    (lambda d: d["transicoes"]["aprovar"]["formulario"].append({"campo": "parecer"}), "campos de formulário repetidos"),
    (lambda d: d["transicoes"]["arquivar"].update(de="cancelado"), "parte do estado final 'cancelado'"),
])
def test_erros_de_referencia(mudanca, trecho):
    erros = _erros(_alterar(mudanca))
    assert any(trecho in e for e in erros), erros


def test_estado_inalcancavel():
    erros = _erros(_alterar(lambda d: d["estados"].update(orfao={"rotulo": "Órfão", "final": True})))
    assert any("inalcançáveis" in e and "orfao" in e for e in erros)


def test_beco_sem_saida():
    def mudar(d):
        del d["transicoes"]["arquivar"]
    erros = _erros(_alterar(mudar))
    assert any("'aprovado' não é final e não tem transição de saída" in e for e in erros)
    assert any("inalcançáveis" in e and "arquivado" in e for e in erros)


def test_marco_obrigatorio_ausente():
    erros = _erros(_alterar(lambda d: d["estados"]["conferido"].pop("marco")))
    assert any("marcos obrigatórios ausentes: conferido" in e for e in erros)


def test_precedencia_de_marcos_violada_por_atalho():
    # aprovar direto da conferência sem passar pelo estado "conferido"
    def mudar(d):
        d["transicoes"]["atalho"] = {"de": "em_conferencia", "para": "aprovado", "papel": "aprovador"}
    erros = _erros(_alterar(mudar))
    assert any("precedência de marcos violada" in e and "aprovado" in e for e in erros)


def test_precedencia_respeitada_com_etapa_inserida():
    def mudar(d):
        d["estados"]["juridico"] = {"rotulo": "Jurídico"}
        d["transicoes"]["conferir"]["para"] = "juridico"
        d["transicoes"]["parecer"] = {"de": "juridico", "para": "conferido", "papel": "aprovador"}
    d = construir(_alterar(mudar))
    assert [e.codigo for e in d.caminho_principal()][:4] == ["rascunho", "em_conferencia", "juridico", "conferido"]


def test_origem_curinga_vale_para_todos_os_estados_nao_finais():
    dados = _alterar(lambda d: d["transicoes"]["cancelar"].update(de="*"))
    d = construir(dados)
    assert d.transicoes["cancelar"].parte_de("aprovado")


def test_item_com_dois_blocos_e_rejeitado():
    erros = _erros(_alterar(lambda d: d["transicoes"]["enviar"].update(
        guardas=[{"campo_preenchido": {"campo": "a"}, "valor_positivo": {"campo": "valor"}}])))
    assert any("exatamente um bloco" in e for e in erros)


def test_curinga_nao_parte_de_estado_final():
    dados = _alterar(lambda d: d["transicoes"]["cancelar"].update(de="*"))
    d = construir(dados)
    finais = [c for c, e in d.estados.items() if e.final]
    assert finais and not any(d.transicoes["cancelar"].parte_de(f) for f in finais)
    assert d.transicoes["cancelar"].curinga


def test_acao_padrao_e_o_codigo_e_pode_ser_renomeada():
    d = construir(_alterar(lambda d: d["transicoes"]["enviar"].update(acao="submeter")))
    assert d.transicoes["enviar"].acao == "submeter"
    assert d.transicao_por_acao("submeter").codigo == "enviar"
    assert d.transicoes["conferir"].acao == "conferir"


def test_acao_repetida_no_mesmo_estado_e_rejeitada():
    def mudar(d):
        origem = d["transicoes"]["enviar"]["de"]
        d["transicoes"]["enviar_bis"] = {**d["transicoes"]["enviar"], "de": origem, "acao": "enviar"}
    assert any("repetida" in e for e in _erros(_alterar(mudar)))


def test_acao_igual_ao_codigo_de_outra_transicao_e_rejeitada():
    erros = _erros(_alterar(lambda d: d["transicoes"]["enviar"].update(acao="conferir")))
    assert any("código de outra transição" in e for e in erros)


def test_etiquetas_de_estado():
    d = construir(_alterar(lambda d: d["estados"]["rascunho"].update(etiquetas=["editavel", "inicio"])))
    assert d.estados_com_etiqueta("editavel") == ("rascunho",)
