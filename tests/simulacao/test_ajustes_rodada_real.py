"""Ajustes da simulação depois da primeira rodada real com agentes Claude (C01 + C09, todos os setores):
relógio no dia simulado, banco com dados antigos, e ferramentas que faltavam aos agentes."""

import datetime as dt
import types
from decimal import Decimal

import pytest
from django.core.management import CommandError, call_command
from django.urls import reverse
from django.utils import timezone

from apps.pagamentos.domain_models import EstadoProcesso
from apps.verbas_indenizatorias.models import ReembolsoCombustivel
from simulacao.agentes import Kit
from simulacao.agentes_setores import KitContasAPagar
from simulacao.balcao import Balcao
from simulacao.navegacao import Sessao
from simulacao.relogio import no_dia
from tests.fabricas_verbas import diaria_veiculo_proprio

pytestmark = pytest.mark.django_db

pytest.importorskip("anthropic")


def test_relogio_mostra_o_dia_simulado_e_a_sessao_continua_valida(personas):
    sessao = Sessao(personas["operador"].user)
    dia = timezone.localdate() + dt.timedelta(days=60)  # além da validade da sessão criada hoje
    with no_dia(dia):
        assert timezone.localdate() == dia and timezone.now().date() == dia
        resposta = sessao.get(reverse("pagamentos:home_detail"))
    assert resposta.status == 200 and "login" not in resposta.url_final
    assert timezone.localdate() != dia


def test_simular_recusa_banco_com_processos_antigos(builder):
    builder.em_status(EstadoProcesso.A_EMPENHAR)
    with pytest.raises(CommandError, match="já tem 1 processo"):
        call_command("simular", "C01")


class _KitDeTeste(Kit):
    def __init__(self, usuario, visiveis):
        self.visiveis = visiveis
        super().__init__(types.SimpleNamespace(balcao=Balcao("teste", usuario), ctx=None))

    def refs_visiveis(self):
        return self.visiveis


def test_quem_ve_o_processo_ve_o_reembolso_que_ele_paga(builder, personas):
    processo = builder.em_status(EstadoProcesso.A_PAGAR_ENVIADO_PARA_AUTORIZACAO, tipo="VERBAS INDENIZATÓRIAS")
    diaria = diaria_veiculo_proprio(builder.credor(tipo="PF"))
    reembolso = ReembolsoCombustivel.objects.create(diaria=diaria, numero_sequencial="R1", processo=processo,
                                                    preco_combustivel=Decimal(6), distancia_km=Decimal(300))
    kit = _KitDeTeste(personas["ordenador"].user, {f"processo:{processo.pk}"})
    assert f"reembolso:{reembolso.pk}" in kit.detalhar(f"processo:{processo.pk}")
    assert "combustível" in kit.detalhar(f"reembolso:{reembolso.pk}")
    with pytest.raises(PermissionError):
        kit.detalhar(f"diaria:{diaria.pk}")  # a diária não é paga por esse processo


def test_executar_etapa_indisponivel_explica_em_vez_de_sem_tela(builder, personas):
    processo = builder.em_status(EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO)
    kit = _KitDeTeste(personas["operador"].user, {f"processo:{processo.pk}"})
    texto = KitContasAPagar.executar_etapa(kit, f"processo:{processo.pk}", "lancar")
    assert "não oferece 'lancar'" in texto and "enviar_para_autorizacao" in texto
    assert not kit.resultados  # nada foi tentado nas telas
