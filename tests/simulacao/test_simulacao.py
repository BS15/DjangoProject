"""Simulação dos setores (Fase 0): o caminho feliz anda de ponta a ponta pelas telas e o
diagnóstico explica onde um caso parou. Ver simulacao/README.md."""

import json

import pytest

from simulacao.carga import Acervo
from simulacao.management.commands.simular import rodar

pytestmark = pytest.mark.django_db(transaction=False)


def test_acervo_carrega_e_gabarito_cobre_todos_os_casos():
    acervo = Acervo.carregar()
    assert len(acervo.casos) >= 16
    assert set(acervo.casos) <= set(acervo.gabarito)
    for caso in acervo.casos.values():
        for d in acervo.gabarito[caso.id].get("defeitos", []):
            assert d in acervo.defeitos, f"{caso.id} cita defeito inexistente {d}"


def test_caso_feliz_chega_a_arquivado_pelas_telas(tmp_path):
    rodada, correcoes, relatorio = rodar(["C01"], saida=tmp_path)

    (c01,) = correcoes
    assert c01.situacao == "CONFERE", c01.detalhes
    assert c01.estado == "ARQUIVADO"
    papeis = {(r.agente, r.acao) for r in rodada.registros if r.ok}
    # Cada etapa feita pelo setor certo, com o próprio usuário.
    assert ("isabel_costa", "atestar_nota") in papeis
    assert ("diego_farias", "autorizar") in papeis
    assert ("gabriela_rocha", "contabilizar") in papeis
    assert ("hugo_martins", "aprovar_conselho") in papeis
    assert relatorio.exists() and (tmp_path / "trace.jsonl").exists()
    resumo = json.loads((tmp_path / "resumo.json").read_text(encoding="utf-8"))
    assert resumo["situacoes"] == {"CONFERE": 1}


def test_boleto_pelo_bruto_e_barrado_e_o_setor_corrige(tmp_path):
    """C02: o boleto cobra o bruto; o sistema barra o comprovante, o setor desfaz o lançamento,
    pede o boleto pelo líquido e paga o valor certo."""
    rodada, correcoes, _ = rodar(["C02"], saida=tmp_path)

    (c02,) = correcoes
    assert c02.situacao == "CONFERE", c02.detalhes
    assert c02.estado == "ARQUIVADO"
    (defeito,) = c02.defeitos
    assert defeito["resultado"].startswith("barrado pelo sistema em 'registrar_comprovante'")
    acoes = [r.acao for r in rodada.registros if r.caso == "C02"]
    assert "desfazer_lancamento" in acoes
    assert any(a["tipo"] == "contato_externo" for a in rodada.contexto.achados)


def test_diagnostico_explica_onde_o_caso_parou(tmp_path):
    """C08: a conta chega vencida; com o relógio no dia simulado, o sistema já barra o lançamento."""
    rodada, correcoes, _ = rodar(["C08"], saida=tmp_path)

    (c08,) = correcoes
    assert c08.estado == "A PAGAR - AUTORIZADO"
    (diag,) = rodada.diagnosticos
    saida = next(s for s in diag["saidas"] if s["acao"] == "lancar")
    assert saida["quem_pode"]
    assert any("Pagamento em atraso não é permitido" in falha for falha in diag["ultimas_falhas"])


def test_diarias_reembolso_e_suprimento(tmp_path):
    """Verbas e suprimento pelas telas: diária com reembolso paga e prestada (C09), diária fora de SC
    com a autorização do COFECI anexada e a autoaprovação barrada (C11), diária sobreposta barrada no cadastro
    (C12) e suprimento concedido, gasto, prestado e encerrado (C14)."""
    rodada, correcoes, _ = rodar(["C09", "C11", "C12", "C14"], saida=tmp_path)
    por_caso = {c.caso: c for c in correcoes}

    c09 = por_caso["C09"]
    assert c09.situacao == "CONFERE", c09.detalhes
    assert c09.estado == "PAGA · prestação ACEITA · reembolso PAGA"
    assert any("1100.00 km" in d and "R$ 1397.00" in d for d in c09.detalhes)

    c11 = por_caso["C11"]
    assert c11.situacao == "CONFERE", c11.detalhes
    assert c11.estado.startswith("PAGA")
    (d11,) = c11.defeitos
    assert d11["resultado"].startswith("barrado: cadastrar_diaria") and "próprio beneficiário" in d11["resultado"]
    assert any(a["tipo"] == "decisao" and "carla_mendes" in a["descricao"] for a in rodada.contexto.achados)
    assert not any(a["tipo"] == "sem_tela" for a in rodada.contexto.achados)

    (d10,) = por_caso["C12"].defeitos
    assert por_caso["C12"].situacao == "CONFERE"
    assert d10["resultado"].startswith("barrado: cadastrar_diaria") and "Conflito de datas" in d10["resultado"]

    c14 = por_caso["C14"]
    assert c14.estado == "ENCERRADO · prestação ENCERRADA · processo ARQUIVADO"
    assert c14.situacao == "DEFEITO_PASSOU"  # a revisão ingênua aprova despesas vedadas (julgamento humano)
    assert any("saldo devolvido R$ 32.60" in d for d in c14.detalhes)


def test_rodada5_vencimento_padrao_cofeci_e_limitrofe(tmp_path):
    """Casos da rodada 5: NF sem vencimento recebe o prazo padrão da instalação (C17); diária fora de SC
    sem a autorização do COFECI é barrada e o servidor busca o documento (C22); reembolso para município
    limítrofe é barrado no cálculo e cancelado (C23); reembolso por vários trechos soma o mapa (C24)."""
    rodada, correcoes, _ = rodar(["C17", "C22", "C23", "C24"], saida=tmp_path)
    por_caso = {c.caso: c for c in correcoes}

    assert por_caso["C17"].situacao == "CONFERE", por_caso["C17"].detalhes

    d18 = next(d for d in por_caso["C22"].defeitos if d["id"] == "D18")
    assert d18["resultado"].startswith("barrado: solicitar") and "COFECI" in d18["resultado"]
    assert por_caso["C22"].estado.startswith("PAGA")
    assert not any(a["tipo"] == "sem_tela" for a in rodada.contexto.achados)

    c23 = por_caso["C23"]
    assert c23.situacao == "CONFERE", c23.detalhes
    assert c23.estado.endswith("reembolso CANCELADO / ANULADO")
    (d19,) = c23.defeitos
    assert d19["resultado"].startswith("barrado: informar_calculo")

    c24 = por_caso["C24"]
    assert c24.situacao == "CONFERE", c24.detalhes
    assert any("390.00 km" in d and "R$ 495.30" in d for d in c24.detalhes)
