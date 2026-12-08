"""Progresso da rodada no terminal: dia, papel, ferramentas, custo; relatório parcial no Ctrl+C."""

import io
import time

import pytest
from django.core.management import call_command

from simulacao.management.commands.simular import rodar
from simulacao.politicas import POLITICAS
from simulacao.progresso import Progresso

pytestmark = pytest.mark.django_db(transaction=False)


def test_progresso_mostra_dia_papel_ferramentas_e_custo(tmp_path):
    pytest.importorskip("anthropic")
    from tests.simulacao.test_agentes_claude import CerebroRoteirizado, _ia

    ia = _ia(CerebroRoteirizado(), ["ordenador"], limite=5.0)
    texto = io.StringIO()
    with Progresso(texto, verbosidade=3, batida=0) as progresso:
        progresso.abrir_log(tmp_path)
        rodar(["C07"], saida=tmp_path, ia=ia, progresso=progresso)
    saida = texto.getvalue()
    assert "Rodada com 1 caso(s): C07" in saida
    assert "── Dia 1/60" in saida and "📬 C07 chega para" in saida
    assert "🤖 ordenador (diego_farias, claude-opus-5-5) começa a trabalhar" in saida
    assert "🔧 ver_caixa_de_entrada()" in saida and "🔧 autorizar_pagamento(ref=processo:" in saida
    assert "de 5.00" in saida and "✔ ordenador terminou" in saida
    assert "✓ contas_a_pagar (elisa_souza) empenhar" in saida  # ação determinística que muda estado
    assert "Fim da simulação: todos os processos" in saida
    # O mesmo texto vai para progresso.log, para acompanhar com tail -f.
    assert (tmp_path / "progresso.log").read_text(encoding="utf-8") == saida


def test_verbosidade_zero_so_mostra_inicio_e_fim(tmp_path):
    texto = io.StringIO()
    with Progresso(texto, verbosidade=0) as progresso:
        rodar(["C01"], saida=tmp_path, progresso=progresso)
    linhas = texto.getvalue().splitlines()
    assert len(linhas) == 2 and "Rodada com 1 caso(s)" in linhas[0] and "Fim da simulação" in linhas[1]


def test_ctrl_c_para_a_mesa_e_escreve_relatorio_parcial(tmp_path, monkeypatch):
    original = POLITICAS["ordenador"].trabalhar

    def interromper(self):
        if self.ctx.dia.day >= 6:
            raise KeyboardInterrupt
        return original(self)

    monkeypatch.setattr(POLITICAS["ordenador"], "trabalhar", interromper)
    texto = io.StringIO()
    with Progresso(texto) as progresso:
        rodada, correcoes, relatorio = rodar(["C01"], saida=tmp_path, progresso=progresso)
    assert rodada.motivo_parada.startswith("interrompida pelo usuário (Ctrl+C)")
    assert relatorio.exists() and (tmp_path / "trace.jsonl").exists()
    assert "Ctrl+C: parando a mesa e escrevendo o relatório parcial" in texto.getvalue()
    assert correcoes and correcoes[0].estado != "ARQUIVADO"


def test_batimento_avisa_enquanto_a_api_demora():
    texto = io.StringIO()
    with Progresso(texto, batida=0.2) as progresso:
        progresso.aguardando("ordenador pensando (aguardando a API)")
        time.sleep(1.5)
    assert "… ordenador pensando (aguardando a API) há" in texto.getvalue()


def test_comando_mostra_onde_acompanhar_e_onde_esta_o_relatorio(tmp_path):
    texto = io.StringIO()
    call_command("simular", "C01", saida=str(tmp_path), stdout=texto)
    saida = texto.getvalue()
    assert f"tail -f {tmp_path / 'progresso.log'}" in saida
    assert "── Dia 1/60" in saida
    assert f"Simulação concluída. Relatório: {tmp_path}" in saida
