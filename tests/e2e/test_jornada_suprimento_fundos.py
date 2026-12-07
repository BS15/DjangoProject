"""Jornada: suprimento de fundos da concessão ao encerramento, no navegador, com cada papel.

1. O operador de contas a pagar (grupo canônico) preenche e envia o formulário de concessão.
2. O processo é pago pela esteira (empenho → autorização → crédito no cartão); aqui ele é posto em
   "Pago - Em Conferência" por carga, porque a esteira HTTP já é coberta em
   ``tests/fluxos/test_suprimentos.py::test_esteira_completa_via_http``.
3. O suprido acha o suprimento no painel, abre o hub, lança uma despesa com a nota em PDF e envia a
   prestação pelo modal (comprovante da devolução do saldo + termo de fidedignidade).
4. O operador chega à fila pelo botão do painel, abre a prestação e clica em "Aprovar e Encerrar".

Regressões: no hub, "Cancelar Suprimento" e "Registrar Devolução Manual" eram links GET para
actions só POST (HTTP 405), e a fila de revisão não tinha link em lugar algum.
"""

from decimal import Decimal

import pytest
from django.urls import reverse

from apps.pagamentos.domain_models import DevolucaoProcessual, EstadoProcesso
from apps.suprimentos.models import PrestacaoContasSuprimento, SuprimentoDeFundos
from commons.workflow.carga import posicionar
from tests.conftest import pdf_bytes, status_de
from tests.e2e.navegador_django import navegador

pytestmark = pytest.mark.django_db


@pytest.fixture
def suprido(persona_factory, builder):
    persona = persona_factory("suprido", perms=["suprimentos.pode_adicionar_despesas_suprimento"])
    persona.credor = builder.credor(usuario=persona.user, tipo="PF", nome="Suprida da Jornada")
    return persona


def _pdf(nome):
    return {"name": nome, "mimeType": "application/pdf", "buffer": pdf_bytes()}


def test_suprimento_da_concessao_ao_encerramento(personas, suprido):
    operador = personas["operador"]

    # 1. Concessão pelo operador.
    with navegador(operador.client) as nav:
        pagina = nav.abrir(reverse("suprimentos:suprimentos_list"))
        page = pagina.page
        pagina.agir("novo suprimento", page.click, "text=Novo Suprimento")
        page.wait_for_selector("#id_suprido")
        pagina.agir("suprido", page.select_option, "#id_suprido", str(suprido.credor.pk))
        page.fill("#id_lotacao", "Fiscalização")
        page.fill("#id_valor_liquido", "500.00")
        page.fill("#id_taxa_saque", "10.00")
        page.fill("#id_inicio_periodo", "2026-01-01")
        page.fill("#id_fim_periodo", "2026-01-31")
        page.fill("#id_data_recibo", "2026-01-02")
        pagina.agir("salva concessão", page.click, "#mainForm button[type=submit]")
        page.wait_for_load_state()
        pagina.assert_sem_problemas()

    suprimento = SuprimentoDeFundos.objects.get()
    processo = suprimento.processo
    assert status_de(processo) == EstadoProcesso.A_EMPENHAR
    posicionar(processo, EstadoProcesso.PAGO_EM_CONFERENCIA)  # crédito no cartão (esteira coberta no pytest)

    # 2. O suprido lança a despesa e envia a prestação.
    with navegador(suprido.client) as nav:
        pagina = nav.abrir(reverse("suprimentos:suprimentos_list"))
        page = pagina.page
        hub = reverse("suprimentos:suprimento_detail", args=[suprimento.pk])
        pagina.agir("abre o hub", page.click, f"a[href='{hub}']")
        page.wait_for_selector("text=Registrar Nova Despesa")
        assert page.locator("text=Cancelar Suprimento").count() == 0  # comando do backoffice

        pagina.agir("nova despesa", page.click, "text=Registrar Nova Despesa")
        page.wait_for_selector("#id_estabelecimento")
        page.fill("#id_data", "2026-01-10")
        page.fill("#id_estabelecimento", "Papelaria Central")
        page.fill("#id_nota_fiscal", "123")
        page.fill("#id_detalhamento", "Material de expediente")
        page.fill("#id_valor", "180.00")
        page.set_input_files("#id_arquivo", _pdf("nf.pdf"))
        pagina.agir("salva despesa", page.click, "#mainForm button[type=submit]")
        page.wait_for_selector("text=Papelaria Central")

        pagina.agir("abre modal de envio", page.click, "button[data-bs-target='#modalEnviarPrestacao']")
        page.wait_for_selector("#modalEnviarPrestacao.show")
        page.set_input_files("#modalEnviarPrestacao #id_comprovante_devolucao", _pdf("gru.pdf"))
        page.fill("#modalEnviarPrestacao #id_data_devolucao", "2026-02-01")
        page.check("#modalEnviarPrestacao #id_confirma_fidedignidade")
        pagina.agir("confirma envio", page.click, "#modalEnviarPrestacao button[type=submit]")
        page.wait_for_selector("text=Aguardando Revisão")
        pagina.assert_sem_problemas()

    prestacao = PrestacaoContasSuprimento.objects.get(suprimento=suprimento)
    assert prestacao.status == PrestacaoContasSuprimento.STATUS_ENVIADA
    assert suprimento.despesas.get().valor == Decimal("180.00")

    # 3. O operador revisa e aprova; o hub não tem mais links GET para actions POST.
    with navegador(operador.client) as nav:
        visita = nav.visitar(reverse("suprimentos:suprimento_detail", args=[suprimento.pk]), clicar=True)
        assert not visita.problemas(), visita.problemas()

        pagina = nav.abrir(reverse("suprimentos:suprimentos_list"))
        page = pagina.page
        pagina.agir("fila de revisão", page.click, "text=Prestações a Revisar")
        detalhe = reverse("suprimentos:revisar_prestacao_detail", args=[prestacao.pk])
        page.wait_for_selector(f"a[href='{detalhe}']")
        pagina.agir("abre a prestação", page.click, f"a[href='{detalhe}']")
        page.wait_for_selector("text=Aprovar e Encerrar")
        pagina.agir("aprova", page.click, "text=Aprovar e Encerrar")
        page.wait_for_load_state()
        assert any("aprovação" in d for d in pagina.visita.dialogos)
        pagina.assert_sem_problemas()

    prestacao.refresh_from_db()
    suprimento.refresh_from_db()
    assert prestacao.status == PrestacaoContasSuprimento.STATUS_ENCERRADA
    assert suprimento.status.status_choice == "ENCERRADO"
    assert DevolucaoProcessual.objects.get(processo=processo).valor_devolvido == Decimal("320.00")


def test_revisor_devolve_para_correcao_e_suprido_ve_o_motivo(personas, suprido, builder):
    from apps.suprimentos.models import StatusChoicesSuprimentoDeFundos
    from apps.suprimentos.services.prestacao import (
        enviar_prestacao_suprimento,
        obter_ou_criar_prestacao_suprimento,
    )

    operador = personas["operador"]
    processo = builder.criar(EstadoProcesso.A_EMPENHAR, tipo="SUPRIMENTO DE FUNDOS", credor=suprido.credor,
                             valor=Decimal("100.00"))
    suprimento = SuprimentoDeFundos.objects.create(
        suprido=suprido.credor, valor_liquido=Decimal("100.00"), taxa_saque=Decimal(0),
        inicio_periodo="2026-01-01", fim_periodo="2026-01-31",
        status=StatusChoicesSuprimentoDeFundos.objects.get_or_create(status_choice="ABERTO")[0], processo=processo,
    )
    posicionar(processo, EstadoProcesso.PAGO_EM_CONFERENCIA)
    suprimento.despesas.create(data="2026-01-10", estabelecimento="Loja", detalhamento="Item", nota_fiscal="9",
                               valor=Decimal("100.00"))
    prestacao = enviar_prestacao_suprimento(obter_ou_criar_prestacao_suprimento(suprimento), None, None, suprido.user)

    with navegador(operador.client) as nav:
        pagina = nav.abrir(reverse("suprimentos:revisar_prestacao_detail", args=[prestacao.pk]))
        page = pagina.page
        page.fill("#motivo_devolucao", "Falta a nota da Loja")
        pagina.agir("devolve", page.click, "text=Devolver para Correção")
        page.wait_for_load_state()
        pagina.assert_sem_problemas()

    prestacao.refresh_from_db()
    assert prestacao.status == PrestacaoContasSuprimento.STATUS_ABERTA

    with navegador(suprido.client) as nav:
        pagina = nav.abrir(reverse("suprimentos:suprimento_detail", args=[suprimento.pk]))
        assert "Falta a nota da Loja" in pagina.page.inner_text("#alerta-devolucao")
        assert pagina.page.locator("button[data-bs-target='#modalEnviarPrestacao']").count() == 1
        pagina.assert_sem_problemas()
