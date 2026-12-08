"""Parcelas de contrato: cadastro do contrato, regras da parcela, guarda do workflow e telas."""

import datetime
import uuid
from decimal import Decimal

import pytest
from django.contrib.auth.models import Permission
from django.core.exceptions import ValidationError
from django.urls import reverse

from apps.cadastros.models import Credor
from apps.pagamentos.domain_models import (
    PARCELAS_DE_CONTRATO,
    Contrato,
    EstadoProcesso,
    FormasDePagamento,
    Processo,
    TiposDePagamento,
)
from apps.pagamentos.fluxo import vigente
from apps.pagamentos.forms import ContratoForm, ProcessoForm
from apps.pagamentos.workflow_regras import parcela_de_contrato_valida
from commons.workflow.carga import posicionar

pytestmark = pytest.mark.django_db


def _credor(nome="Construtora Beira-Mar"):
    return Credor.objects.create(nome=nome, cpf_cnpj=f"{uuid.uuid4().int % 10**14:014d}", tipo="PJ")


@pytest.fixture(autouse=True)
def _sem_redirect_https(settings):
    # Com DEBUG=False (CI) o settings liga SECURE_SSL_REDIRECT; o client de teste usa http.
    settings.SECURE_SSL_REDIRECT = False


@pytest.fixture
def tipo_parcelas():
    return TiposDePagamento.objects.get_or_create(tipo_pagamento=PARCELAS_DE_CONTRATO)[0]


@pytest.fixture
def contrato():
    return Contrato.objects.create(
        numero="CT-030/2026",
        credor=_credor(),
        objeto="Manutenção predial: telhado, fachada e pintura",
        valor_total=Decimal("45000.00"),
        quantidade_parcelas=3,
        data_inicio=datetime.date(2026, 12, 1),
    )


@pytest.fixture
def parcela(tipo_parcelas, contrato):
    forma = FormasDePagamento.objects.get_or_create(forma_pagamento="BOLETO")[0]

    def factory(numero, valor, *, estado=EstadoProcesso.AGUARDANDO_LIQUIDACAO, credor=None, salvar=True):
        processo = Processo(
            credor=credor or contrato.credor,
            valor_bruto=Decimal(valor),
            valor_liquido=Decimal(valor),
            forma_pagamento=forma,
            tipo_pagamento=tipo_parcelas,
            contrato=contrato,
            parcela_numero=numero,
        )
        return posicionar(processo, estado) if salvar else processo

    return factory


def _erros(processo):
    with pytest.raises(ValidationError) as exc:
        processo.clean()
    return exc.value.message_dict


def test_parcela_valida_passa(parcela):
    processo = parcela(1, "18000.00", salvar=False)
    processo.clean()
    assert parcela_de_contrato_valida(processo) == []


def test_tipo_parcelas_exige_contrato_e_numero(tipo_parcelas, contrato, parcela):
    processo = parcela(1, "100.00", salvar=False)
    processo.contrato = None
    processo.parcela_numero = None
    erros = _erros(processo)
    assert "contrato" in erros
    assert "parcela_numero" in erros


def test_contrato_so_em_processo_do_tipo_parcelas(processo_factory, contrato):
    processo = processo_factory()
    processo.contrato = contrato
    processo.parcela_numero = 1
    assert "contrato" in _erros(processo)


def test_credor_deve_ser_o_contratado(parcela):
    processo = parcela(1, "100.00", credor=_credor("Outra Empresa"), salvar=False)
    assert "credor" in _erros(processo)


def test_parcela_repetida_e_recusada(parcela):
    parcela(1, "18000.00")
    processo = parcela(1, "100.00", salvar=False)
    assert "parcela_numero" in _erros(processo)


def test_parcela_acima_das_previstas_e_recusada(parcela):
    processo = parcela(4, "100.00", salvar=False)
    assert "parcela_numero" in _erros(processo)


def test_soma_das_parcelas_nao_passa_do_valor_total(parcela):
    parcela(1, "18000.00")
    parcela(2, "13500.00")
    processo = parcela(3, "13500.01", salvar=False)
    erros = _erros(processo)
    assert "saldo disponível: R$ 13.500,00" in erros["contrato"][0]
    # A guarda do workflow aplica a mesma regra (o valor bruto só fecha com as notas).
    assert parcela_de_contrato_valida(processo)


def test_parcela_cancelada_libera_numero_e_saldo(parcela, contrato):
    parcela(1, "18000.00", estado=EstadoProcesso.CANCELADO_ANULADO)
    processo = parcela(1, "45000.00", salvar=False)
    processo.clean()
    assert contrato.saldo == Decimal("45000.00")


def test_saldo_pago_e_proxima_parcela(parcela, contrato):
    parcela(1, "18000.00", estado=EstadoProcesso.PAGO_A_CONTABILIZAR)
    parcela(2, "13500.00")
    assert contrato.valor_pago == Decimal("18000.00")
    assert contrato.valor_comprometido == Decimal("31500.00")
    assert contrato.saldo == Decimal("13500.00")
    assert contrato.proxima_parcela == 3


def test_guarda_na_transicao_de_envio_para_autorizacao():
    transicao = vigente().transicoes["enviar_para_autorizacao"]
    assert "parcela_de_contrato_valida" in [g.nome for g in transicao.guardas]


def test_formulario_do_contrato_nao_baixa_valor_abaixo_do_comprometido(parcela, contrato):
    parcela(1, "18000.00")
    dados = {
        "numero": contrato.numero, "credor": contrato.credor_id, "objeto": contrato.objeto,
        "valor_total": "10000.00", "data_inicio": "2026-12-01", "ativo": "on",
    }
    form = ContratoForm(dados, instance=contrato)
    assert not form.is_valid()
    assert "valor_total" in form.errors


def test_capa_marca_tipo_parcelas_e_oferece_contratos(tipo_parcelas, contrato):
    form = ProcessoForm(prefix="processo")
    assert f'data-tipo-parcelas-contrato="{tipo_parcelas.pk}"' in str(form["tipo_pagamento"])
    assert contrato in form.fields["contrato"].queryset


def test_telas_de_contrato(client, user_factory, contrato, parcela):
    parcela(1, "18000.00")
    usuario = user_factory("operador")
    usuario.user_permissions.add(
        Permission.objects.get(codename="operador_contas_a_pagar", content_type__app_label="pagamentos")
    )
    client.force_login(usuario)

    lista = client.get(reverse("pagamentos:contratos_list"))
    assert lista.status_code == 200
    assert "CT-030/2026" in lista.content.decode()

    detalhe = client.get(reverse("pagamentos:contrato_detail", kwargs={"pk": contrato.pk}))
    assert detalhe.status_code == 200
    assert "27.000,00" in detalhe.content.decode() or "27000" in detalhe.content.decode()

    resposta = client.post(reverse("pagamentos:add_contrato_action"), {
        "numero": "CT-031/2026", "credor": contrato.credor_id, "objeto": "Reforma do auditório",
        "valor_total": "9000.00", "quantidade_parcelas": "2", "data_inicio": "2026-12-10", "ativo": "on",
    })
    assert resposta.status_code == 302
    assert Contrato.objects.filter(numero="CT-031/2026").exists()


def test_tela_de_novo_processo_mostra_contrato_e_parcela(client, user_factory, tipo_parcelas, contrato):
    usuario = user_factory("cadastro")
    usuario.user_permissions.add(
        Permission.objects.get(codename="pode_editar_processos_pagamento", content_type__app_label="pagamentos")
    )
    client.force_login(usuario)
    html = client.get(reverse("pagamentos:processo_create")).content.decode()
    assert 'name="processo-contrato"' in html
    assert 'name="processo-parcela_numero"' in html
    assert "data-bloco-parcela-contrato" in html
    assert "CT-030/2026" in html
