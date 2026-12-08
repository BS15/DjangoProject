"""Ferramentas de desenvolvedor: telas abrem e o gerador produz dados coerentes com os fluxos.

Rotas montadas apenas com DEBUG=True; aqui usamos um URLconf que as monta explicitamente.
"""

from decimal import Decimal

import pytest
from django.test import Client
from django.urls import reverse

pytest.importorskip("faker", reason="Faker vem de requirements-dev.txt")

from apps.pagamentos.domain_models import ESTADOS_PROCESSO_PRE_AUTORIZACAO
from apps.verbas_indenizatorias.constants import EstadoVerba
from apps.verbas_indenizatorias.models import Diaria

pytestmark = [pytest.mark.django_db, pytest.mark.urls("tests.desenvolvedor.urls_debug")]


@pytest.fixture
def admin_client(personas, tmp_path, monkeypatch):
    from apps.desenvolvedor import views_desenvolvedor

    monkeypatch.setattr(views_desenvolvedor, "_CREDENCIAIS_USUARIOS_TESTE_PATH", tmp_path / "credenciais.txt")
    client = Client(raise_request_exception=False)
    client.force_login(personas["admin"].user)
    return client


@pytest.mark.parametrize(
    "nome",
    [
        "desenvolvedor:gerar_dados_fake_list",
        "desenvolvedor:permissoes_dev_list",
        "desenvolvedor:api_permissoes_dev",
        "desenvolvedor:teste_pdfs_list",
    ],
)
def test_telas_de_desenvolvedor_abrem(nome, admin_client):
    resposta = admin_client.get(reverse(nome))
    assert resposta.status_code == 200


def test_sidebar_exibe_ferramentas_de_desenvolvedor(admin_client):
    html = admin_client.get(reverse("pagamentos:home_detail")).content.decode()
    for nome in ("gerar_dados_fake_list", "teste_pdfs_list", "permissoes_dev_list"):
        assert reverse(f"desenvolvedor:{nome}") in html


def test_pdf_dummy_exige_post(admin_client):
    resposta = admin_client.get(reverse("desenvolvedor:gerar_dummy_pdf_action", args=[1]))
    assert resposta.status_code == 405


def test_gerador_cria_diarias_coerentes_com_o_fluxo(admin_client):
    resposta = admin_client.post(
        reverse("desenvolvedor:gerar_dados_fake_list"),
        {"n_processos": 15, "n_documentos": 0, "n_retencoes": 0, "n_diarias": 12},
    )
    assert resposta.status_code == 200

    diarias = list(Diaria.objects.select_related("processo", "processo__tipo_pagamento"))
    # Nenhuma diária é perdida por validação de domínio.
    assert len(diarias) == 12
    pre_autorizacao = {s.value for s in ESTADOS_PROCESSO_PRE_AUTORIZACAO}
    for d in diarias:
        status = d.estado
        if d.processo_id:
            # Vinculada a partir de REVISADA: o vínculo leva a diária a ENVIADA PARA PAGAMENTO.
            assert status == EstadoVerba.ENVIADA_PAGAMENTO
            assert d.autorizada is True
            assert d.processo.estado in pre_autorizacao
            assert d.processo.tipo_pagamento.tipo_pagamento == "VERBAS INDENIZATÓRIAS"
        else:
            assert status in {
                EstadoVerba.RASCUNHO, EstadoVerba.SOLICITADA, EstadoVerba.APROVADA, EstadoVerba.REVISADA,
            }
            assert d.autorizada == (status in {EstadoVerba.APROVADA, EstadoVerba.REVISADA})


@pytest.mark.parametrize(("extraorcamentario", "pode_liquidar"), [(True, False), (False, True)])
def test_gerador_respeita_estado_de_entrada_do_processo(extraorcamentario, pode_liquidar):
    """Extraorçamentários nascem em A PAGAR - PENDENTE AUTORIZAÇÃO: nunca liquidação."""
    from apps.desenvolvedor.views_desenvolvedor import _estados_fake_para
    from apps.pagamentos.domain_models import EstadoProcesso, Processo

    processo = Processo(extraorcamentario=extraorcamentario)

    estados = _estados_fake_para(processo)
    assert EstadoProcesso.A_EMPENHAR not in estados
    assert (EstadoProcesso.AGUARDANDO_LIQUIDACAO in estados) is pode_liquidar
    assert EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO in estados


def test_gerador_respeita_origem_dos_processos(admin_client):
    """Processos avulsos não usam tipos reservados nem pulam o estado de entrada do workflow."""
    from apps.pagamentos.domain_models import EstadoProcesso, Processo

    resposta = admin_client.post(
        reverse("desenvolvedor:gerar_dados_fake_list"),
        {"n_processos": 60, "n_documentos": 0, "n_retencoes": 0, "n_diarias": 0},
    )
    assert resposta.status_code == 200
    assert Processo.objects.count() == 60
    # Verbas, suprimento e impostos nascem só no módulo de origem.
    assert not Processo.objects.filter(
        tipo_pagamento__tipo_pagamento__in=["VERBAS INDENIZATÓRIAS", "SUPRIMENTO DE FUNDOS", "IMPOSTOS"]
    ).exists()
    extraorcamentarios = Processo.objects.filter(extraorcamentario=True)
    assert extraorcamentarios.exists()
    assert not extraorcamentarios.filter(
        estado__in=[EstadoProcesso.A_EMPENHAR, EstadoProcesso.AGUARDANDO_LIQUIDACAO]
    ).exists()


def test_gerador_cria_processos_de_verbas_so_por_agrupamento(admin_client):
    """Todo processo de verbas gerado vem do agrupamento: tem diárias e valor igual à soma delas."""
    import random

    from django.db.models import Sum

    # O gerador sorteia estado e agrupamento: sem semente, às vezes nenhuma diária é agrupada (falha rara no CI).
    random.seed(20261208)

    from apps.pagamentos.domain_models import EstadoProcesso, Processo

    resposta = admin_client.post(
        reverse("desenvolvedor:gerar_dados_fake_list"),
        {"n_processos": 0, "n_documentos": 0, "n_retencoes": 0, "n_diarias": 40},
    )
    assert resposta.status_code == 200
    processos = Processo.objects.filter(tipo_pagamento__tipo_pagamento="VERBAS INDENIZATÓRIAS")
    assert processos.exists()
    for processo in processos:
        diarias = Diaria.objects.filter(processo=processo)
        assert diarias.exists()
        total = diarias.aggregate(t=Sum("valor_total"))["t"] or Decimal(0)
        assert processo.valor_bruto == total
        assert processo.valor_liquido == total
        assert processo.estado == EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO


@pytest.mark.parametrize("tipo", ["VERBAS INDENIZATÓRIAS", "SUPRIMENTO DE FUNDOS", "IMPOSTOS"])
def test_cadastro_manual_nao_oferece_tipos_reservados(tipo, builder):
    """Tipos reservados só nascem no módulo de origem; o processo que já é do tipo continua com ele."""
    from apps.pagamentos.domain_models import EstadoProcesso, TiposDePagamento
    from apps.pagamentos.forms import ProcessoForm

    reservado, _ = TiposDePagamento.objects.get_or_create(tipo_pagamento=tipo)
    comum, _ = TiposDePagamento.objects.get_or_create(tipo_pagamento="COMPRAS EVENTUAIS")

    opcoes = ProcessoForm().fields["tipo_pagamento"].queryset
    assert comum in opcoes
    assert reservado not in opcoes

    existente = builder.criar(EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO, tipo=tipo)
    assert reservado in ProcessoForm(instance=existente).fields["tipo_pagamento"].queryset


def test_gerador_cria_datas_de_pagamento_coerentes(admin_client):
    """Só processo pago tem data de pagamento, e ela não passa do vencimento nem de hoje."""
    from django.utils import timezone

    from apps.pagamentos.domain_models import EstadoProcesso, Processo

    resposta = admin_client.post(
        reverse("desenvolvedor:gerar_dados_fake_list"),
        {"n_processos": 60, "n_documentos": 0, "n_retencoes": 0, "n_diarias": 0},
    )
    assert resposta.status_code == 200
    pagos = {EstadoProcesso.PAGO_EM_CONFERENCIA, EstadoProcesso.ARQUIVADO}
    hoje = timezone.localdate()
    com_data = 0
    for processo in Processo.objects.all():
        if processo.estado not in pagos:
            assert processo.data_pagamento is None, processo.estado
            continue
        assert processo.data_pagamento is not None
        assert processo.data_pagamento <= processo.data_vencimento
        assert processo.data_pagamento <= hoje
        processo.full_clean()
        com_data += 1
    assert com_data
