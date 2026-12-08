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


def test_beneficiario_preenche_o_modelo_de_relatorio_de_viagem_e_anexa(headstart, persona_factory, builder):
    """Rodada 4 (C10/C13): não havia onde escrever o relatório; agora o agente preenche o modelo da tela."""
    from apps.verbas_indenizatorias.constants import EstadoVerba
    from apps.verbas_indenizatorias.models import Diaria, PrestacaoContasDiaria
    from commons.workflow.carga import posicionar
    from simulacao.agentes import KitBeneficiario

    usuario = persona_factory("viajante")
    credor = builder.credor(tipo="PF", usuario=usuario.user)
    diaria = Diaria(beneficiario=credor, tipo_solicitacao="INICIAL", data_saida=dt.date(2027, 1, 14),
                    data_retorno=dt.date(2027, 1, 15), cidade_origem="Blumenau", cidade_destino="Lages",
                    objetivo="Fiscalização", quantidade_diarias=Decimal("1.5"), valor_total=Decimal("450.00"))
    posicionar(diaria, EstadoVerba.PAGA)
    kit = _KitDeTeste(usuario.user, {f"diaria:{diaria.pk}"})
    kit._caso = lambda ref: ""
    texto = KitBeneficiario.preencher_relatorio_de_viagem(
        kit, f"diaria:{diaria.pk}", {"2027-01-14": "Fiscalização de 4 imobiliárias", "2027-01-15": "Retorno"})
    assert "OK" in texto, texto
    prestacao = PrestacaoContasDiaria.objects.get(diaria=diaria)
    (doc,) = prestacao.documentos.all()
    assert doc.tipo.tipo_documento == "RELATÓRIO DE VIAGEM"


def test_corrigir_capa_muda_a_forma_de_pagamento_pela_tela(builder, personas):
    """Rodada 5 (C21): o agente achava que não havia tela para trocar TED por boleto depois do cadastro."""
    from apps.pagamentos.domain_models import FormasPagamento

    processo = builder.em_status(EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO)
    boleto, _ = FormasPagamento.objects.get_or_create(forma_pagamento="GERENCIADOR/BOLETO BANCÁRIO")
    assert processo.forma_pagamento_id != boleto.pk
    valor_antes = processo.valor_bruto
    r = Balcao("teste", personas["operador"].user).corrigir_capa(processo, forma_pagamento=boleto)
    processo.refresh_from_db()
    assert r.ok, r.resposta.resumo() if r.resposta else r
    assert processo.forma_pagamento_id == boleto.pk
    assert processo.valor_bruto == valor_antes  # o resto da capa segue como estava
