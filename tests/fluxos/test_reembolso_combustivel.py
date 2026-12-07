"""Reembolso de combustível — regra CRECI-SC.

Diária com meio de transporte veículo próprio dá direito a reembolso de combustível:
20% × preço médio da gasolina no estado para o período × km rodados. O operador de contas a pagar
informa o preço e os km; o sistema calcula. O reembolso fica vinculado a uma diária e é pago em
processo próprio (agrupamento de reembolsos revisados), não no processo da diária.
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
from tests.fabricas_verbas import diaria_veiculo_proprio, veiculo_proprio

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
        html = operador.get(url).content.decode()
        assert "Reembolso de Combustível" in html
        assert f"?diaria={diaria.pk}" in html

        _cadastrar(operador, diaria)
        reembolso = ReembolsoCombustivel.objects.get()
        html = operador.get(url).content.decode()
        assert reverse("verbas_indenizatorias:reembolso_detail", args=[reembolso.pk]) in html
        assert f"?diaria={diaria.pk}" not in html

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


def _post_trechos(persona, diaria, linhas):
    """Envia o formset de trechos: ``linhas`` = [(trecho_ou_None, campos, apagar)]."""
    dados = {
        "trechos-TOTAL_FORMS": str(len(linhas)),
        "trechos-INITIAL_FORMS": str(sum(1 for t, _, _ in linhas if t)),
        "trechos-MIN_NUM_FORMS": "0",
        "trechos-MAX_NUM_FORMS": "1000",
    }
    for i, (trecho, campos, apagar) in enumerate(linhas):
        if trecho:
            dados[f"trechos-{i}-id"] = str(trecho.pk)
        dados[f"trechos-{i}-diaria"] = str(diaria.pk)
        for chave, valor in campos.items():
            dados[f"trechos-{i}-{chave}"] = valor
        if apagar:
            dados[f"trechos-{i}-DELETE"] = "on"
    return persona.post(reverse("verbas_indenizatorias:salvar_trechos_diaria_action", args=[diaria.pk]), dados)


def _campos(trecho):
    return {
        "ordem": str(trecho.ordem), "origem": trecho.origem, "destino": trecho.destino,
        "data": trecho.data.isoformat(), "meio_de_transporte": str(trecho.meio_de_transporte_id),
    }


@pytest.fixture
def aereo():
    meio, _ = MeiosDeTransporte.objects.get_or_create(meio_de_transporte="AÉREO")
    return meio


class TestTrechos:
    def test_diaria_nasce_com_ida_e_volta_no_meio_informado(self, diaria):
        trechos = list(diaria.trechos.all())
        assert [(t.ordem, t.origem, t.destino, t.data) for t in trechos] == [
            (1, diaria.cidade_origem, diaria.cidade_destino, diaria.data_saida),
            (2, diaria.cidade_destino, diaria.cidade_origem, diaria.data_retorno),
        ]
        assert all(t.meio_de_transporte_id == diaria.meio_de_transporte_id for t in trechos)
        assert diaria.usa_veiculo_proprio

    def test_volta_de_veiculo_proprio_torna_a_diaria_elegivel(self, operador, builder, aereo):
        diaria = diaria_veiculo_proprio(builder.credor(tipo="PF"), estado=EstadoVerba.APROVADA, meio=aereo)
        assert not diaria.usa_veiculo_proprio
        ida, volta = diaria.trechos.all()
        proprio = veiculo_proprio()
        resposta = _post_trechos(operador, diaria, [
            (ida, _campos(ida), False),
            (volta, {**_campos(volta), "meio_de_transporte": str(proprio.pk)}, False),
        ])
        assert resposta.status_code == 302
        assert diaria.usa_veiculo_proprio
        assert diaria.descricao_meios_transporte == "AÉREO / VEICULO PROPRIO"

        _cadastrar(operador, diaria, distancia_km="550")
        reembolso = ReembolsoCombustivel.objects.get()
        assert reembolso.valor_total == Decimal("698.39")  # 0,20 × 6,349 × 550 = 698,39
        assert list(reembolso.trechos_veiculo_proprio) == [volta]

    def test_novo_trecho_pela_linha_em_branco(self, operador, diaria, aereo):
        ida, volta = diaria.trechos.all()
        resposta = _post_trechos(operador, diaria, [
            (ida, _campos(ida), False),
            (volta, {**_campos(volta), "ordem": "3"}, False),
            (None, {"ordem": "2", "origem": diaria.cidade_destino, "destino": "BRASILIA",
                    "data": diaria.data_retorno.isoformat(), "meio_de_transporte": str(aereo.pk)}, False),
        ])
        assert resposta.status_code == 302
        assert [t.destino for t in diaria.trechos.all()] == [diaria.cidade_destino, "BRASILIA", diaria.cidade_origem]

    def test_reembolso_ativo_exige_trecho_de_veiculo_proprio(self, operador, diaria, aereo):
        _cadastrar(operador, diaria)
        ida, volta = diaria.trechos.all()
        resposta = _post_trechos(operador, diaria, [
            (ida, {**_campos(ida), "meio_de_transporte": str(aereo.pk)}, False),
            (volta, {**_campos(volta), "meio_de_transporte": str(aereo.pk)}, False),
        ])
        assert resposta.status_code == 400
        assert "cancele o reembolso" in resposta.content.decode()
        assert diaria.usa_veiculo_proprio

    def test_trecho_fora_do_periodo_e_recusado(self, operador, diaria):
        ida, volta = diaria.trechos.all()
        resposta = _post_trechos(operador, diaria, [
            (ida, {**_campos(ida), "data": "2001-01-01"}, False),
            (volta, _campos(volta), False),
        ])
        assert resposta.status_code == 400
        assert diaria.trechos.get(pk=ida.pk).data == diaria.data_saida

    def test_roteiro_nao_fica_vazio(self, operador, diaria):
        ida, volta = diaria.trechos.all()
        resposta = _post_trechos(operador, diaria, [(ida, _campos(ida), True), (volta, _campos(volta), True)])
        assert resposta.status_code == 400
        assert diaria.trechos.count() == 2

    def test_diaria_paga_nao_altera_roteiro(self, operador, builder, aereo):
        diaria = diaria_veiculo_proprio(builder.credor(tipo="PF"), estado=EstadoVerba.PAGA)
        ida, volta = diaria.trechos.all()
        _post_trechos(operador, diaria, [
            (ida, {**_campos(ida), "meio_de_transporte": str(aereo.pk)}, False), (volta, _campos(volta), False),
        ])
        assert diaria.trechos.get(pk=ida.pk).meio_de_transporte_id != aereo.pk
        html = operador.get(reverse("verbas_indenizatorias:trechos_diaria_spoke", args=[diaria.pk])).content.decode()
        assert "Salvar roteiro" not in html

    def test_tela_da_diaria_mostra_o_roteiro(self, operador, diaria):
        html = operador.get(reverse("verbas_indenizatorias:diaria_detail", args=[diaria.pk])).content.decode()
        assert 'id="card-roteiro"' in html
        assert reverse("verbas_indenizatorias:trechos_diaria_spoke", args=[diaria.pk]) in html


class TestQuilometragemPeloOperador:
    """Pedido do usuário (2026-12-07): a solicitação da diária não pede km; cada trecho só tem cidades,
    data e meio. Os km do reembolso são informados pelo operador de contas a pagar, consultando um
    serviço de mapas; o sistema oferece o link da rota dos trechos em veículo próprio."""

    def test_solicitacao_e_trechos_nao_pedem_km(self):
        from apps.verbas_indenizatorias.forms import DiariaForm, TrechoDiariaForm

        for form in (DiariaForm, TrechoDiariaForm):
            assert not [c for c in form.base_fields if "km" in c or "distancia" in c]
        assert "distancia_km" in ReembolsoForm.base_fields

    def test_rota_liga_os_trechos_de_veiculo_proprio(self, diaria):
        url = diaria.url_rota_veiculo_proprio()
        assert url.startswith("https://www.google.com/maps/dir/?api=1&")
        consulta = parse_qs(urlparse(url).query)
        assert consulta["origin"] == [diaria.cidade_origem]
        assert consulta["destination"] == [diaria.cidade_origem]
        assert consulta["waypoints"] == [diaria.cidade_destino]
        assert consulta["travelmode"] == ["driving"]

    def test_so_trechos_de_veiculo_proprio_entram_na_rota(self, diaria, aereo):
        ida = diaria.trechos.order_by("ordem").first()
        ida.meio_de_transporte = aereo
        ida.save()
        consulta = parse_qs(urlparse(diaria.url_rota_veiculo_proprio()).query)
        assert consulta["origin"] == [diaria.cidade_destino]
        assert consulta["destination"] == [diaria.cidade_origem]
        assert "waypoints" not in consulta

    def test_cadastro_mostra_trechos_e_link_da_rota(self, operador, diaria):
        resposta = operador.get(reverse("verbas_indenizatorias:reembolso_create") + f"?diaria={diaria.pk}")
        rota = resposta.context["form"].rotas_veiculo_proprio()[str(diaria.pk)]
        assert rota["url"] == diaria.url_rota_veiculo_proprio()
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
