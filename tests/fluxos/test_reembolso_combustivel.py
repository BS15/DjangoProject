"""Reembolso de combustível.

Diária com meio de transporte veículo próprio dá direito a pedir reembolso de combustível:
percentual (CRECI-SC: 20%) × preço médio da gasolina no estado para o período × km rodados.
A diária segue a SCD (origem, destino(s), um meio de transporte); o reembolso é uma solicitação à
parte, opcional, pedida junto com a diária, com os trechos feitos em veículo próprio. O contas a pagar
informa o preço e os km; o sistema calcula. O reembolso é pago em processo próprio (agrupamento de
reembolsos revisados), não no processo da diária.

Regras que dependem da norma do órgão (CRECI-SC: distância mínima de 50 km, destino não limítrofe,
autorização do COFECI fora de SC) ficam desligadas no código base e são ligadas por configuração.
"""

from decimal import Decimal
from urllib.parse import parse_qs, urlparse

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse

from apps.pagamentos.domain_models import EstadoProcesso
from apps.verbas_indenizatorias.constants import EstadoVerba
from apps.verbas_indenizatorias.forms import ReembolsoForm
from apps.verbas_indenizatorias.models import (
    MeiosDeTransporte,
    ReembolsoCombustivel,
    calcular_valor_reembolso_combustivel,
)
from apps.verbas_indenizatorias.services.processo_integration import (
    pagar_verbas_do_processo,
)
from commons.workflow.carga import posicionar
from tests.conftest import mensagens
from tests.fabricas_verbas import (
    dados_trechos,
    diaria_veiculo_proprio,
    ida_e_volta,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def operador(persona_factory):
    return persona_factory(
        "operador_reembolso",
        perms=[
            "verbas_indenizatorias.pode_visualizar_verbas",
            "verbas_indenizatorias.pode_gerenciar_reembolsos",
            "verbas_indenizatorias.pode_gerenciar_diarias",
            "verbas_indenizatorias.pode_agrupar_verbas",
            "pagamentos.operador_contas_a_pagar",
        ],
    )


@pytest.fixture
def diaria(builder):
    return diaria_veiculo_proprio(builder.credor(tipo="PF"), estado=EstadoVerba.APROVADA)


def _dados(diaria, **extra):
    dados = {
        "diaria": diaria.pk,
        "numero_sequencial": "RC-001/2026",
        "preco_combustivel": "6.349",
        "distancia_km": "1100.50",
        "objetivo": "",
    }
    dados.update(extra)
    return dados


def _cadastrar(operador, diaria, **extra):
    return operador.post(reverse("verbas_indenizatorias:add_reembolso_action"), _dados(diaria, **extra), follow=True)


class TestCalculo:
    def test_vinte_por_cento_do_preco_vezes_km(self):
        # 0,20 × 6,349 × 1.100,50 = 1.397,41349 → 1.397,41
        assert calcular_valor_reembolso_combustivel(Decimal("6.349"), Decimal("1100.50"), Decimal(20)) == Decimal("1397.41")

    def test_arredonda_meio_centavo_para_cima(self):
        # 0,20 × 6,125 × 10 = 12,25 exato; 0,20 × 6,125 × 10,02 = 12,2745 → 12,27
        assert calcular_valor_reembolso_combustivel(Decimal("6.125"), Decimal("10.02"), Decimal(20)) == Decimal("12.27")
        assert calcular_valor_reembolso_combustivel(Decimal("5.005"), Decimal(1), Decimal(50)) == Decimal("2.50")

    def test_percentual_vem_da_configuracao_e_fica_gravado(self, diaria, settings):
        settings.VERBAS_PERCENTUAL_REEMBOLSO_COMBUSTIVEL = "25"
        reembolso = ReembolsoCombustivel.objects.create(
            diaria=diaria, numero_sequencial="X", preco_combustivel=Decimal(6), distancia_km=Decimal(100)
        )
        assert reembolso.percentual_reembolso == Decimal(25)
        assert reembolso.valor_total == Decimal("150.00")
        settings.VERBAS_PERCENTUAL_REEMBOLSO_COMBUSTIVEL = "20"
        reembolso.objetivo = "Ajuste"
        reembolso.save()
        assert reembolso.valor_total == Decimal("150.00")


class TestCadastro:
    def test_operador_informa_preco_e_km_e_sistema_calcula(self, operador, diaria):
        resposta = _cadastrar(operador, diaria, valor_total="99999.99")
        assert "Reembolso cadastrado com sucesso." in mensagens(resposta)
        reembolso = ReembolsoCombustivel.objects.get()
        assert reembolso.valor_total == Decimal("1397.41")
        assert reembolso.preco_combustivel == Decimal("6.349")
        assert reembolso.percentual_reembolso == Decimal(20)
        assert reembolso.estado == EstadoVerba.RASCUNHO

    def test_dados_da_viagem_vem_da_diaria(self, operador, diaria, builder):
        outro = builder.credor(tipo="PF")
        _cadastrar(operador, diaria, beneficiario=outro.pk, data_saida="2020-01-01", cidade_destino="LAGES")
        reembolso = ReembolsoCombustivel.objects.get()
        assert reembolso.beneficiario_id == diaria.beneficiario_id
        assert (reembolso.data_saida, reembolso.data_retorno) == (diaria.data_saida, diaria.data_retorno)
        assert (reembolso.cidade_origem, reembolso.cidade_destino) == (diaria.cidade_origem, diaria.cidade_destino)
        assert reembolso.objetivo == diaria.objetivo
        assert reembolso.processo_id is None

    def test_processo_nao_e_escolhido_no_cadastro(self, operador, diaria, builder):
        processo = builder.criar(EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO, tipo="VERBAS INDENIZATÓRIAS")
        _cadastrar(operador, diaria, processo=processo.pk)
        assert ReembolsoCombustivel.objects.get().processo_id is None

    def test_erro_mostra_o_formulario_com_os_dados(self, operador, diaria):
        resposta = operador.post(
            reverse("verbas_indenizatorias:add_reembolso_action"), _dados(diaria, distancia_km="0"),
        )
        assert resposta.status_code == 400
        assert not ReembolsoCombustivel.objects.exists()
        html = resposta.content.decode()
        assert 'value="6.349"' in html
        assert resposta.context["form"].errors["distancia_km"]

    def test_diaria_sem_veiculo_proprio_e_recusada(self, operador, builder):
        aereo, _ = MeiosDeTransporte.objects.get_or_create(meio_de_transporte="AÉREO")
        diaria = diaria_veiculo_proprio(builder.credor(tipo="PF"), estado=EstadoVerba.APROVADA, meio=aereo)
        resposta = operador.post(reverse("verbas_indenizatorias:add_reembolso_action"), _dados(diaria))
        assert resposta.status_code == 400
        assert not ReembolsoCombustivel.objects.exists()
        with pytest.raises(ValidationError, match="veículo próprio"):
            ReembolsoCombustivel.objects.create(
                diaria_id=diaria.pk, numero_sequencial="X", preco_combustivel=1, distancia_km=1
            )

    def test_um_reembolso_ativo_por_diaria(self, operador, diaria):
        _cadastrar(operador, diaria)
        resposta = operador.post(reverse("verbas_indenizatorias:add_reembolso_action"), _dados(diaria))
        assert resposta.status_code == 400
        assert ReembolsoCombustivel.objects.count() == 1

    def test_reembolso_cancelado_libera_a_diaria(self, operador, diaria):
        _cadastrar(operador, diaria)
        reembolso = ReembolsoCombustivel.objects.get()
        operador.post(
            reverse("verbas_indenizatorias:cancelar_reembolso_action", args=[reembolso.pk]), {"justificativa": "Erro de km"}
        )
        reembolso.refresh_from_db()
        assert reembolso.estado == EstadoVerba.CANCELADO
        _cadastrar(operador, diaria, numero_sequencial="RC-002/2026")
        assert ReembolsoCombustivel.objects.count() == 2

    @pytest.mark.parametrize("estado", [EstadoVerba.PAGA, EstadoVerba.CANCELADO, EstadoVerba.REJEITADA])
    def test_diaria_encerrada_nao_aceita_reembolso(self, operador, builder, estado):
        diaria = diaria_veiculo_proprio(builder.credor(tipo="PF"), estado=estado)
        resposta = operador.post(reverse("verbas_indenizatorias:add_reembolso_action"), _dados(diaria))
        assert resposta.status_code == 400
        assert not ReembolsoCombustivel.objects.exists()

    def test_tela_de_cadastro_lista_so_diarias_elegiveis(self, operador, diaria, builder):
        aereo, _ = MeiosDeTransporte.objects.get_or_create(meio_de_transporte="AÉREO")
        de_aviao = diaria_veiculo_proprio(builder.credor(tipo="PF"), estado=EstadoVerba.APROVADA, meio=aereo)
        resposta = operador.get(reverse("verbas_indenizatorias:reembolso_create") + f"?diaria={diaria.pk}")
        assert resposta.status_code == 200
        opcoes = {d.pk for d in resposta.context["form"].fields["diaria"].queryset}
        assert diaria.pk in opcoes and de_aviao.pk not in opcoes
        assert resposta.context["form"].initial["diaria"] == str(diaria.pk)


class TestFluxoCompleto:
    def test_cadastro_ate_pagamento_em_processo_proprio(self, operador, builder):
        processo_da_diaria = builder.criar(EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO, tipo="VERBAS INDENIZATÓRIAS")
        diaria = diaria_veiculo_proprio(
            builder.credor(tipo="PF"), estado=EstadoVerba.ENVIADA_PAGAMENTO, processo=processo_da_diaria
        )

        _cadastrar(operador, diaria)
        reembolso = ReembolsoCombustivel.objects.get()
        for acao in ("solicitar_autorizacao_reembolso_action", "autorizar_reembolso_action"):
            operador.post(reverse(f"verbas_indenizatorias:{acao}", args=[reembolso.pk]))
        reembolso.refresh_from_db()
        assert reembolso.estado == EstadoVerba.APROVADA

        painel = operador.get(reverse("verbas_indenizatorias:revisar_solicitacoes_list"))
        assert any(item["id"] == reembolso.pk for item in painel.context["solicitacoes"])
        operador.post(reverse("verbas_indenizatorias:aprovar_revisao_solicitacao_action", args=["reembolso", reembolso.pk]))
        reembolso.refresh_from_db()
        assert reembolso.estado == EstadoVerba.REVISADA

        resposta = operador.post(
            reverse("verbas_indenizatorias:agrupar_verbas_detail", args=["reembolso"]),
            {"verbas_selecionadas": [reembolso.pk]},
            follow=True,
        )
        textos = mensagens(resposta)
        assert not any("PCD" in t for t in textos), textos
        reembolso.refresh_from_db()
        processo = reembolso.processo
        assert processo is not None and processo.pk != processo_da_diaria.pk
        assert processo.valor_bruto == Decimal("1397.41")
        assert processo.credor_id == diaria.beneficiario_id

        posicionar(processo, EstadoProcesso.PAGO_EM_CONFERENCIA)
        pagar_verbas_do_processo(processo, operador.user)
        reembolso.refresh_from_db()
        assert reembolso.estado == EstadoVerba.PAGA

    def test_diaria_com_reembolso_ativo_nao_e_cancelada(self, operador, diaria):
        _cadastrar(operador, diaria)
        reembolso = ReembolsoCombustivel.objects.get()
        url = reverse("verbas_indenizatorias:cancelar_diaria_action", args=[diaria.pk])
        resposta = operador.post(url, {"justificativa": "Viagem desmarcada"}, follow=True)
        assert any("Cancele o reembolso" in t for t in mensagens(resposta))
        diaria.refresh_from_db()
        assert diaria.estado == EstadoVerba.APROVADA

        operador.post(
            reverse("verbas_indenizatorias:cancelar_reembolso_action", args=[reembolso.pk]),
            {"justificativa": "Viagem desmarcada"},
        )
        operador.post(url, {"justificativa": "Viagem desmarcada"})
        diaria.refresh_from_db()
        assert diaria.estado == EstadoVerba.CANCELADO


class TestTelas:
    def test_diaria_de_veiculo_proprio_mostra_o_reembolso(self, operador, diaria):
        url = reverse("verbas_indenizatorias:diaria_detail", args=[diaria.pk])
        pedido = reverse("verbas_indenizatorias:solicitar_reembolso_diaria_spoke", args=[diaria.pk])
        html = operador.get(url).content.decode()
        assert "Reembolso de Combustível" in html
        assert pedido in html

        _cadastrar(operador, diaria)
        reembolso = ReembolsoCombustivel.objects.get()
        html = operador.get(url).content.decode()
        assert reverse("verbas_indenizatorias:reembolso_detail", args=[reembolso.pk]) in html
        assert pedido not in html

    def test_detalhe_do_reembolso_mostra_o_calculo(self, operador, diaria):
        _cadastrar(operador, diaria)
        reembolso = ReembolsoCombustivel.objects.get()
        html = operador.get(reverse("verbas_indenizatorias:reembolso_detail", args=[reembolso.pk])).content.decode()
        assert "20% × R$ 6,349/L" in html
        assert "1397,41" in html

    @pytest.mark.parametrize(
        "lista,destino",
        [
            ("reembolsos_list", "reembolso_create"),
            ("jetons_list", "jeton_create"),
            ("auxilios_list", "auxilio_create"),
        ],
    )
    def test_botao_novo_das_listas_abre_o_formulario(self, persona_factory, lista, destino):
        admin = persona_factory("admin_listas", superuser=True)
        html = admin.get(reverse(f"verbas_indenizatorias:{lista}")).content.decode()
        url = reverse(f"verbas_indenizatorias:{destino}")
        assert f'href="{url}"' in html
        assert admin.get(url).status_code == 200


@pytest.fixture
def aereo():
    meio, _ = MeiosDeTransporte.objects.get_or_create(meio_de_transporte="AÉREO")
    return meio


@pytest.fixture
def dono(persona_factory):
    """Funcionário sem grupo que cadastra a diária (qualquer funcionário solicita)."""
    return persona_factory("solicitante_diaria")


@pytest.fixture
def rascunho(builder, dono):
    return diaria_veiculo_proprio(builder.credor(tipo="PF"), estado=EstadoVerba.RASCUNHO, criado_por=dono.user)


def _pedir(persona, diaria, linhas=None):
    linhas = ida_e_volta(diaria) if linhas is None else linhas
    return persona.post(reverse("verbas_indenizatorias:solicitar_reembolso_diaria_action", args=[diaria.pk]),
                        dados_trechos(linhas))


def _salvar_trechos(persona, reembolso, linhas):
    existentes = sum(1 for linha in linhas if "id" in linha)
    return persona.post(reverse("verbas_indenizatorias:salvar_trechos_reembolso_action", args=[reembolso.pk]),
                        dados_trechos(linhas, existentes=existentes))


def _linha(trecho, **mudancas):
    return {"id": trecho.pk, "reembolso": trecho.reembolso_id, "ordem": trecho.ordem, "origem": trecho.origem,
            "destino": trecho.destino, "data": trecho.data, **mudancas}


class TestDiariaSegueASCD:
    """A diária guarda origem, destino(s) e um meio de transporte, como a SCD; sem roteiro."""

    def test_diaria_nao_tem_trechos(self, diaria):
        assert not hasattr(diaria, "trechos")
        assert diaria.usa_veiculo_proprio
        assert diaria.descricao_meios_transporte == "VEICULO PROPRIO"

    def test_diaria_de_aviao_nao_da_reembolso(self, builder, aereo):
        diaria = diaria_veiculo_proprio(builder.credor(tipo="PF"), estado=EstadoVerba.APROVADA, meio=aereo)
        assert not diaria.usa_veiculo_proprio

    def test_formularios_da_diaria_e_dos_trechos_nao_pedem_km(self):
        from apps.verbas_indenizatorias.forms import DiariaForm, TrechoReembolsoForm

        for form in (DiariaForm, TrechoReembolsoForm):
            assert not [c for c in form.base_fields if "km" in c or "distancia" in c]
        assert "distancia_km" in ReembolsoForm.base_fields


class TestPedidoJuntoComADiaria:
    def test_solicitante_pede_com_os_trechos_de_carro(self, dono, rascunho):
        tela = dono.get(reverse("verbas_indenizatorias:solicitar_reembolso_diaria_spoke", args=[rascunho.pk]))
        assert tela.status_code == 200
        assert "Incluir pedido de reembolso" in tela.content.decode()
        resposta = _pedir(dono, rascunho, [ida_e_volta(rascunho)[0]])
        assert resposta.status_code == 302
        reembolso = rascunho.reembolsos_combustivel.get()
        assert reembolso.estado == EstadoVerba.RASCUNHO
        assert [(t.origem, t.destino) for t in reembolso.trechos.all()] == [(rascunho.cidade_origem, rascunho.cidade_destino)]
        assert reembolso.beneficiario_id == rascunho.beneficiario_id
        assert reembolso.valor_total == 0 and not reembolso.calculo_informado

    def test_tela_traz_ida_e_volta_preenchidas(self, dono, rascunho):
        html = dono.get(reverse("verbas_indenizatorias:solicitar_reembolso_diaria_spoke", args=[rascunho.pk])).content.decode()
        assert f'value="{rascunho.data_saida.isoformat()}"' in html
        assert f'value="{rascunho.data_retorno.isoformat()}"' in html

    def test_reembolso_acompanha_solicitacao_e_autorizacao(self, dono, rascunho, persona_factory):
        _pedir(dono, rascunho)
        reembolso = rascunho.reembolsos_combustivel.get()
        rascunho.transicionar("solicitar", dono.user)
        reembolso.refresh_from_db()
        assert reembolso.estado == EstadoVerba.SOLICITADA
        proponente = persona_factory("proponente_reembolso", perms=["verbas_indenizatorias.pode_autorizar_diarias"])
        rascunho.refresh_from_db()
        rascunho.transicionar("autorizar", proponente.user)
        reembolso.refresh_from_db()
        assert reembolso.estado == EstadoVerba.APROVADA

    def test_diaria_sem_veiculo_proprio_nao_aceita_pedido(self, builder, dono, aereo):
        diaria = diaria_veiculo_proprio(builder.credor(tipo="PF"), estado=EstadoVerba.RASCUNHO, meio=aereo,
                                        criado_por=dono.user)
        assert _pedir(dono, diaria).status_code == 403
        html = dono.get(reverse("verbas_indenizatorias:diaria_detail", args=[diaria.pk])).content.decode()
        assert "Pedir reembolso de combustível" not in html
        assert not ReembolsoCombustivel.objects.exists()

    def test_um_pedido_por_diaria(self, dono, rascunho):
        _pedir(dono, rascunho)
        resposta = _pedir(dono, rascunho)
        assert resposta.status_code == 302
        assert ReembolsoCombustivel.objects.count() == 1

    def test_colega_sem_vinculo_nao_pede(self, persona_factory, rascunho):
        assert _pedir(persona_factory("colega_reembolso"), rascunho).status_code == 403

    def test_trecho_fora_do_periodo_e_recusado(self, dono, rascunho):
        resposta = _pedir(dono, rascunho, [{"origem": "A", "destino": "B", "data": "2001-01-01"}])
        assert resposta.status_code == 400
        assert not ReembolsoCombustivel.objects.exists()

    def test_pedido_sem_trecho_e_recusado(self, dono, rascunho):
        assert _pedir(dono, rascunho, []).status_code == 400
        assert not ReembolsoCombustivel.objects.exists()

    def test_sem_calculo_a_revisao_barra(self, operador, dono, rascunho):
        _pedir(dono, rascunho)
        reembolso = rascunho.reembolsos_combustivel.get()
        posicionar(reembolso, EstadoVerba.APROVADA)
        with pytest.raises(ValidationError, match="sem valor"):
            reembolso.transicionar("revisar", operador.user)


class TestTrechosDoReembolso:
    def test_backoffice_lanca_com_ida_e_volta(self, operador, diaria):
        _cadastrar(operador, diaria)
        reembolso = ReembolsoCombustivel.objects.get()
        assert reembolso.trechos.count() == 2

    def test_operador_ajusta_trechos(self, operador, dono, rascunho):
        _pedir(dono, rascunho)
        reembolso = rascunho.reembolsos_combustivel.get()
        ida, volta = reembolso.trechos.all()
        resposta = _salvar_trechos(operador, reembolso, [
            _linha(ida), _linha(volta, ordem=3),
            {"ordem": 2, "origem": rascunho.cidade_destino, "destino": "LAGES", "data": rascunho.data_retorno},
        ])
        assert resposta.status_code == 302
        assert [t.destino for t in reembolso.trechos.all()] == [rascunho.cidade_destino, "LAGES", rascunho.cidade_origem]

    def test_viagem_com_trecho_em_veiculo_do_orgao(self, operador, dono, rascunho):
        """Caso real (CI de 08/10/2024): carro próprio até a primeira cidade e veículo do órgão depois."""
        _pedir(dono, rascunho)
        reembolso = rascunho.reembolsos_combustivel.get()
        ida, volta = reembolso.trechos.all()
        _salvar_trechos(operador, reembolso, [_linha(ida), _linha(volta, DELETE=True)])
        assert list(reembolso.trechos_veiculo_proprio) == [ida]
        consulta = parse_qs(urlparse(reembolso.url_rota_veiculo_proprio()).query)
        assert consulta["origin"] == [rascunho.cidade_origem]
        assert consulta["destination"] == [rascunho.cidade_destino]
        assert "waypoints" not in consulta

    def test_reembolso_nao_fica_sem_trecho(self, operador, dono, rascunho):
        _pedir(dono, rascunho)
        reembolso = rascunho.reembolsos_combustivel.get()
        ida, volta = reembolso.trechos.all()
        resposta = _salvar_trechos(operador, reembolso, [_linha(ida, DELETE=True), _linha(volta, DELETE=True)])
        assert resposta.status_code == 400
        assert reembolso.trechos.count() == 2

    def test_dono_ajusta_so_em_rascunho(self, dono, rascunho):
        _pedir(dono, rascunho)
        reembolso = rascunho.reembolsos_combustivel.get()
        ida, volta = reembolso.trechos.all()
        assert _salvar_trechos(dono, reembolso, [_linha(ida, destino="LAGES"), _linha(volta)]).status_code == 302
        rascunho.transicionar("solicitar", dono.user)
        assert _salvar_trechos(dono, reembolso, [_linha(ida), _linha(volta)]).status_code == 403
        assert reembolso.trechos.get(pk=ida.pk).destino == "LAGES"

    def test_reembolso_revisado_nao_muda(self, operador, diaria):
        _cadastrar(operador, diaria)
        reembolso = ReembolsoCombustivel.objects.get()
        posicionar(reembolso, EstadoVerba.REVISADA)
        ida, volta = reembolso.trechos.all()
        assert _salvar_trechos(operador, reembolso, [_linha(ida, destino="X"), _linha(volta)]).status_code == 403
        html = operador.get(reverse("verbas_indenizatorias:trechos_reembolso_spoke", args=[reembolso.pk])).content.decode()
        assert "Salvar trechos" not in html


class TestCalculoPeloOperador:
    """Os km do reembolso são informados pelo contas a pagar, consultando um serviço de mapas; o
    sistema oferece o link da rota dos trechos e o print vai como documento comum."""

    def _informar(self, operador, reembolso, **dados):
        base = {"preco_combustivel": "6.349", "distancia_km": "550"}
        base.update(dados)
        return operador.post(
            reverse("verbas_indenizatorias:informar_calculo_reembolso_action", args=[reembolso.pk]), base, follow=True,
        )

    def test_operador_informa_preco_e_km(self, operador, dono, rascunho):
        _pedir(dono, rascunho)
        reembolso = rascunho.reembolsos_combustivel.get()
        html = operador.get(reverse("verbas_indenizatorias:reembolso_detail", args=[reembolso.pk])).content.decode()
        assert 'id="form-calculo-reembolso"' in html and 'id="calculo-pendente"' in html
        resposta = self._informar(operador, reembolso)
        assert "Cálculo registrado: R$ 698.39." in mensagens(resposta)
        reembolso.refresh_from_db()
        assert reembolso.valor_total == Decimal("698.39")  # 0,20 × 6,349 × 550

    def test_solicitante_nao_informa_calculo(self, dono, rascunho):
        _pedir(dono, rascunho)
        reembolso = rascunho.reembolsos_combustivel.get()
        resposta = dono.post(reverse("verbas_indenizatorias:informar_calculo_reembolso_action", args=[reembolso.pk]),
                             {"preco_combustivel": "6", "distancia_km": "100"})
        assert resposta.status_code == 403

    def test_rota_liga_os_trechos(self, operador, diaria):
        _cadastrar(operador, diaria)
        reembolso = ReembolsoCombustivel.objects.get()
        url = reembolso.url_rota_veiculo_proprio()
        assert url.startswith("https://www.google.com/maps/dir/?api=1&")
        consulta = parse_qs(urlparse(url).query)
        assert consulta["origin"] == [diaria.cidade_origem]
        assert consulta["destination"] == [diaria.cidade_origem]
        assert consulta["waypoints"] == [diaria.cidade_destino]
        assert consulta["travelmode"] == ["driving"]

    def test_cadastro_mostra_ida_e_volta_e_link_da_rota(self, operador, diaria):
        resposta = operador.get(reverse("verbas_indenizatorias:reembolso_create") + f"?diaria={diaria.pk}")
        rota = resposta.context["form"].rotas_veiculo_proprio()[str(diaria.pk)]
        assert rota["url"].startswith("https://www.google.com/maps/dir/?api=1&")
        assert len(rota["trechos"]) == 2
        html = resposta.content.decode()
        assert 'id="rotas-diarias"' in html and "Consultar distância no Google Maps" in html
        assert "serviço de mapas" in html

    def test_detalhe_do_reembolso_tem_link_para_conferir(self, operador, diaria):
        _cadastrar(operador, diaria)
        reembolso = ReembolsoCombustivel.objects.get()
        html = operador.get(reverse("verbas_indenizatorias:reembolso_detail", args=[reembolso.pk])).content.decode()
        assert "Conferir distância no Google Maps" in html
        assert "https://www.google.com/maps/dir/?api=1&amp;" in html
        assert "print da rota" in html


class TestRegrasDaInstalacao:
    """Regras CRECI-SC ligadas por configuração. O código base não as impõe (padrão desligado)."""

    def test_codigo_base_nao_impoe_as_regras(self, settings, operador, diaria):
        assert settings.VERBAS_REEMBOLSO_DISTANCIA_MINIMA_KM is None
        assert settings.VERBAS_REEMBOLSO_EXIGE_DESTINO_NAO_LIMITROFE is False
        assert settings.VERBAS_DOCUMENTO_EXIGIDO_FORA_JURISDICAO == ""
        _cadastrar(operador, diaria, distancia_km="10")
        assert ReembolsoCombustivel.objects.get().distancia_km == Decimal(10)
        from apps.verbas_indenizatorias.forms import CalculoReembolsoForm
        assert "destino_nao_limitrofe" not in CalculoReembolsoForm().fields

    @pytest.mark.parametrize("total,aceito", [("99.99", False), ("100", True), ("140", True)])
    def test_distancia_minima_de_ida_vale_em_dobro_para_o_total(self, settings, operador, diaria, total, aceito):
        """CRECI-SC: 50 km de ida. O operador informa o total rodado, que precisa ser de pelo menos 100 km."""
        settings.VERBAS_REEMBOLSO_DISTANCIA_MINIMA_KM = "50"
        resposta = operador.post(reverse("verbas_indenizatorias:add_reembolso_action"),
                                 _dados(diaria, distancia_km=total))
        assert ReembolsoCombustivel.objects.exists() is aceito
        if not aceito:
            erros = str(resposta.context["form"].errors["distancia_km"])
            assert "a partir de 100 km rodados" in erros

    def test_pedido_sem_km_nao_esbarra_na_distancia_minima(self, settings, dono, rascunho):
        settings.VERBAS_REEMBOLSO_DISTANCIA_MINIMA_KM = "50"
        settings.VERBAS_REEMBOLSO_EXIGE_DESTINO_NAO_LIMITROFE = True
        assert _pedir(dono, rascunho).status_code == 302
        assert rascunho.reembolsos_combustivel.exists()

    def test_destino_nao_limitrofe_confirmado_pelo_operador(self, settings, operador, dono, rascunho):
        settings.VERBAS_REEMBOLSO_EXIGE_DESTINO_NAO_LIMITROFE = True
        _pedir(dono, rascunho)
        reembolso = rascunho.reembolsos_combustivel.get()
        url = reverse("verbas_indenizatorias:informar_calculo_reembolso_action", args=[reembolso.pk])
        html = operador.get(reverse("verbas_indenizatorias:reembolso_detail", args=[reembolso.pk])).content.decode()
        assert "destino_nao_limitrofe" in html
        resposta = operador.post(url, {"preco_combustivel": "6", "distancia_km": "300"}, follow=True)
        assert any("limítrofe" in m for m in mensagens(resposta))
        reembolso.refresh_from_db()
        assert not reembolso.calculo_informado
        operador.post(url, {"preco_combustivel": "6", "distancia_km": "300", "destino_nao_limitrofe": "on"})
        reembolso.refresh_from_db()
        assert reembolso.valor_total == Decimal("360.00") and reembolso.destino_nao_limitrofe

    def _diaria_fora(self, builder, dono, **campos):
        return diaria_veiculo_proprio(builder.credor(tipo="PF"), estado=EstadoVerba.RASCUNHO, criado_por=dono.user,
                                      fora_da_jurisdicao=True, **campos)

    def test_fora_da_jurisdicao_sem_exigencia_no_codigo_base(self, builder, dono):
        diaria = self._diaria_fora(builder, dono)
        diaria.transicionar("solicitar", dono.user)
        assert diaria.estado == EstadoVerba.SOLICITADA

    def test_fora_da_jurisdicao_exige_o_documento_configurado(self, settings, builder, dono):
        from django.core.files.base import ContentFile

        from apps.pagamentos.domain_models import TiposDocumento
        from apps.verbas_indenizatorias.models import DocumentoDiaria

        settings.VERBAS_DOCUMENTO_EXIGIDO_FORA_JURISDICAO = "AUTORIZAÇÃO DO COFECI"
        diaria = self._diaria_fora(builder, dono)
        with pytest.raises(ValidationError, match="AUTORIZAÇÃO DO COFECI"):
            diaria.transicionar("solicitar", dono.user)
        tipo = TiposDocumento.objects.create(tipo_documento="AUTORIZAÇÃO DO COFECI")
        DocumentoDiaria.objects.create(diaria=diaria, tipo=tipo, arquivo=ContentFile(b"%PDF-1.4", name="cofeci.pdf"))
        diaria.transicionar("solicitar", dono.user)
        assert diaria.estado == EstadoVerba.SOLICITADA

    def test_tela_de_solicitar_mostra_a_exigencia_sem_erro_500(self, settings, builder, dono):
        """Achado da simulação de setores (C11): a guarda virava erro 500 na tela de solicitar."""
        settings.VERBAS_DOCUMENTO_EXIGIDO_FORA_JURISDICAO = "AUTORIZAÇÃO DO COFECI"
        diaria = self._diaria_fora(builder, dono)
        resposta = dono.post(reverse("verbas_indenizatorias:solicitar_autorizacao_diaria_action", args=[diaria.pk]),
                             follow=True)
        assert resposta.status_code == 200
        assert any("AUTORIZAÇÃO DO COFECI" in m for m in mensagens(resposta)), mensagens(resposta)
        diaria.refresh_from_db()
        assert diaria.estado == EstadoVerba.RASCUNHO

    def test_diaria_dentro_da_jurisdicao_nao_exige(self, settings, builder, dono):
        settings.VERBAS_DOCUMENTO_EXIGIDO_FORA_JURISDICAO = "AUTORIZAÇÃO DO COFECI"
        diaria = diaria_veiculo_proprio(builder.credor(tipo="PF"), estado=EstadoVerba.RASCUNHO, criado_por=dono.user)
        diaria.transicionar("solicitar", dono.user)
        assert diaria.estado == EstadoVerba.SOLICITADA

    def test_headstart_semeia_o_documento_da_instalacao(self, settings):
        from django.core.management import call_command

        from apps.pagamentos.domain_models import TiposDocumento

        settings.VERBAS_DOCUMENTO_EXIGIDO_FORA_JURISDICAO = "Autorização do COFECI"
        call_command("setup_headstart", verbosity=0)
        assert TiposDocumento.objects.filter(
            tipo_documento="AUTORIZAÇÃO DO COFECI", tipo_pagamento__tipo_pagamento="VERBAS INDENIZATÓRIAS"
        ).exists()
