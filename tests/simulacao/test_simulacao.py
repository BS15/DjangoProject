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


def test_diagnostico_explica_onde_o_caso_parou(tmp_path):
    """C02: o boleto cobra o bruto; pagar por ele não fecha com o líquido e o sistema barra."""
    rodada, correcoes, _ = rodar(["C02"], saida=tmp_path)

    (c02,) = correcoes
    assert c02.estado == "LANÇADO - AGUARDANDO COMPROVANTE"
    (diag,) = rodada.diagnosticos
    saida = next(s for s in diag["saidas"] if s["acao"] == "registrar_comprovante")
    assert saida["quem_pode"]
    assert any("Soma dos comprovantes" in falha for falha in diag["ultimas_falhas"])
