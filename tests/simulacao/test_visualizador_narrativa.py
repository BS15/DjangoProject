"""Visualizador: frase de cada ação (simulacao/visualizador/narrativa.py)."""

import pytest

from simulacao.visualizador.categorias import TABELA
from simulacao.visualizador.narrativa import (
    VERBOS,
    contrair,
    descrever_ref,
    motivo_da_falha,
    narrar_acao,
)

PESSOAS = {"elisa_souza": {"nome": "Elisa Souza", "zona_nome": "Contas a Pagar"},
           "diego_farias": {"nome": "Diego Farias", "zona_nome": "Diretoria"}}


def _acao(acao, ok=True, ref="processo:6", antes="a", depois="b", mensagens=(), resposta="", ator="elisa_souza"):
    return {"acao": acao, "ok": ok, "ref": ref, "caso": "C02", "ator": ator, "estado_antes": antes,
            "estado_depois": depois, "detalhe": {"mensagens": [list(m) for m in mensagens], "resposta": resposta}}


def test_toda_acao_conhecida_tem_verbos():
    assert set(TABELA) <= set(VERBOS)


@pytest.mark.parametrize("prefixo, objeto, esperado", [
    ("Anexando documento a", "o processo 2", "Anexando documento ao processo 2"),
    ("Anexando documentos a", "a diária 3", "Anexando documentos à diária 3"),
    ("Registrando a nota fiscal de", "o processo 2", "Registrando a nota fiscal do processo 2"),
    ("Gerando o lote da EFD-Reinf de", "a competência 2026-12", "Gerando o lote da EFD-Reinf da competência 2026-12"),
    ("Lançando despesa em", "o suprimento 1", "Lançando despesa no suprimento 1"),
    ("Empenhando", "o processo 6", "Empenhando o processo 6"),
])
def test_contracoes(prefixo, objeto, esperado):
    assert contrair(prefixo, objeto) == esperado


def test_sucesso_com_encaminhamento_para_outra_pessoa():
    n = narrar_acao(_acao("enviar_para_autorizacao", antes="a_pagar_pendente", depois="a_pagar_enviado"),
                    _acao("autorizar", ator="diego_farias"), PESSOAS, False)
    assert n == {"fazendo": "Enviando para autorização o processo 6 (C02)",
                 "resultado": "Processo 6 enviado para autorização com sucesso → A PAGAR ENVIADO",
                 "encaminhamento": "Encaminhado a Diego Farias (Diretoria) para autorizar"}


def test_falha_mostra_o_motivo_especifico_e_o_passo_seguinte():
    n = narrar_acao(_acao("lancar", ok=False, depois="a", mensagens=[
        ("error", "Nenhum processo foi atualizado. Processo #15: Pagamento em atraso não é permitido.")]),
        None, PESSOAS, False)
    assert n["resultado"] == "Processo 6 não lançado para pagamento: Pagamento em atraso não é permitido."
    assert n["encaminhamento"] == "Fica parado nesta etapa"


def test_feminino_e_estado_final():
    n = narrar_acao(_acao("solicitar", ref="diaria:4", depois="solicitada"), None, PESSOAS, False)
    assert n["resultado"].startswith("Diária 4 solicitada com sucesso")
    n = narrar_acao(_acao("arquivar", depois="arquivado"), None, PESSOAS, True)
    assert n["encaminhamento"] == "Fim da tramitação: pasta vai para o Arquivo"


def test_cadastro_recusado_sem_item_ainda():
    n = narrar_acao(_acao("cadastrar_diaria", ok=False, ref="", mensagens=[
        ("error", "Erro ao salvar. Verifique os campos."),
        ("error", "campo Proponente: O proponente não pode ser o próprio beneficiário.")]), None, PESSOAS, False)
    assert n["fazendo"] == "Cadastrando a diária (C02)"
    assert n["resultado"] == "Não foi possível cadastrar a diária: campo Proponente: O proponente não pode ser " \
                             "o próprio beneficiário."


def test_motivo_vindo_de_resposta_json_e_limite():
    resposta = 'HTTP 200 | {"sucesso": false, "erro": "Soma dos comprovantes diferente do líquido."}'
    assert motivo_da_falha({"resposta": resposta}) == "Soma dos comprovantes diferente do líquido."
    assert len(motivo_da_falha({"mensagens": [["error", "x" * 500]]})) <= 220
    assert descrever_ref("reinf:2026-12") == ("a competência 2026-12", "Competência 2026-12", "f")
