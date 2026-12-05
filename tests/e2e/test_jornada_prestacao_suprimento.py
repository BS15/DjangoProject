"""Jornada E2E 3 — prestação de contas de suprimento de fundos.

docs/fluxos/suprimento_fundos.md §3–5: o suprido registra a despesa pela tela dedicada,
envia a prestação pelo modal (Bootstrap) com comprovante de devolução do saldo e termo de
fidedignidade; o operador revisa e aprova (``confirm``), o suprimento é ENCERRADO e o
processo segue para ``PAGO - EM CONFERÊNCIA`` com a devolução do saldo registrada.
"""

from datetime import date
from decimal import Decimal

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.pagamentos.domain_models import DevolucaoProcessual, ProcessoStatus
from apps.suprimentos.models import (
    DespesaSuprimento,
    PrestacaoContasSuprimento,
    StatusChoicesSuprimentoDeFundos,
    SuprimentoDeFundos,
)
from tests.conftest import pdf_bytes, status_de

PERMS_SUPRIDO = ["suprimentos.pode_adicionar_despesas_suprimento"]
PERMS_REVISOR = ["suprimentos.acesso_backoffice", "suprimentos.pode_gerir_prestacao_contas_suprimento"]


def _pdf(nome):
    return {"name": nome, "mimeType": "application/pdf", "buffer": pdf_bytes()}


def _suprimento_aberto(builder, credor, valor=Decimal("500.00")):
    """Suprimento concedido (a concessão via HTTP é coberta em tests/fluxos/test_suprimentos.py)."""
    status_aberto, _ = StatusChoicesSuprimentoDeFundos.objects.get_or_create(status_choice="ABERTO")
    suprimento = SuprimentoDeFundos.objects.create(
        suprido=credor, lotacao="Fiscalização", valor_liquido=valor, taxa_saque=Decimal(0),
        inicio_periodo=date(2026, 1, 1), fim_periodo=date(2026, 1, 31), data_recibo=date(2026, 1, 2),
        status=status_aberto,
    )
    suprimento.processo = builder.criar(ProcessoStatus.A_EMPENHAR, tipo="SUPRIMENTO DE FUNDOS", credor=credor,
                                        valor=valor)
    suprimento.save(update_fields=["processo"])
    return suprimento


def test_suprido_presta_contas_e_operador_aprova(pagina_de, persona_factory, builder):
    suprido = persona_factory("suprido", perms=PERMS_SUPRIDO)
    revisor = persona_factory("revisor", perms=PERMS_REVISOR)
    suprimento = _suprimento_aberto(builder, builder.credor(usuario=suprido.user, tipo="PF"))
    hub = reverse("suprimentos:suprimento_detail", args=[suprimento.pk])

    # --- Suprido: despesa (§3) -------------------------------------------------------
    pagina = pagina_de(suprido)
    pagina.abrir(hub)
    pagina.get_by_role("link", name="Registrar Nova Despesa").click()
    pagina.fill("#id_data", "2026-01-10")
    pagina.fill("#id_estabelecimento", "Papelaria Central")
    pagina.fill("#id_nota_fiscal", "123")
    pagina.fill("#id_detalhamento", "Material de expediente")
    pagina.fill("#id_valor", "200.00")
    pagina.set_input_files("#id_arquivo", _pdf("nf.pdf"))
    with pagina.expect_navigation():
        pagina.get_by_role("button", name="Adicionar Despesa").click()

    despesa = DespesaSuprimento.objects.get(suprimento=suprimento)
    assert despesa.valor == Decimal("200.00")

    # --- Suprido: envio pelo modal (§4) ------------------------------------------------
    pagina.abrir(hub)
    assert pagina.get_by_text("Papelaria Central").is_visible()
    modal = pagina.locator("#modalEnviarPrestacao")
    assert not modal.is_visible()
    pagina.get_by_role("button", name="Enviar Prestação").click()
    modal.wait_for(state="visible")
    assert "saldo remanescente de R$ 300" in modal.inner_text()

    modal.locator("#id_comprovante_devolucao").set_input_files(_pdf("gru.pdf"))
    modal.locator("#id_data_devolucao").fill("2026-02-01")
    modal.locator("#id_confirma_fidedignidade").check()
    with pagina.expect_navigation():
        modal.get_by_role("button", name="Confirmar Envio").click()

    prestacao = PrestacaoContasSuprimento.objects.get(suprimento=suprimento)
    assert prestacao.status == PrestacaoContasSuprimento.STATUS_ENVIADA
    pagina.abrir(hub)
    assert pagina.get_by_text("Aguardando Revisão", exact=True).is_visible()
    assert pagina.get_by_role("link", name="Registrar Nova Despesa").count() == 0

    # --- Operador: revisão e aprovação (§5) ---------------------------------------------
    pagina_revisor = pagina_de(revisor)
    pagina_revisor.abrir(reverse("suprimentos:revisar_prestacoes_list"))
    detalhe = reverse("suprimentos:revisar_prestacao_detail", args=[prestacao.pk])
    pagina_revisor.locator(f'a[href="{detalhe}"]').first.click()
    pagina_revisor.wait_for_url(f"**{detalhe}")
    assert "R$ 300" in pagina_revisor.inner_text("body"), "A revisão deve anunciar a devolução do saldo."

    with pagina_revisor.expect_navigation():
        pagina_revisor.get_by_role("button", name="Aprovar e Encerrar").click()
    assert pagina_revisor.dialogos and pagina_revisor.dialogos[-1].startswith("Confirma a aprovação")

    prestacao.refresh_from_db()
    suprimento.refresh_from_db()
    assert prestacao.status == PrestacaoContasSuprimento.STATUS_ENCERRADA
    assert suprimento.status.status_choice.upper() == "ENCERRADO"
    assert status_de(suprimento.processo) == ProcessoStatus.PAGO_EM_CONFERENCIA
    assert DevolucaoProcessual.objects.get(processo=suprimento.processo).valor_devolvido == Decimal("300.00")


@pytest.mark.known_bug("BUG-057")
def test_revisor_ve_o_comprovante_de_devolucao(pagina_de, persona_factory, builder):
    """§5: a tela de revisão exibe o comprovante da devolução do saldo num iframe."""
    suprido = persona_factory("suprido", perms=PERMS_SUPRIDO)
    revisor = persona_factory("revisor", perms=PERMS_REVISOR)
    suprimento = _suprimento_aberto(builder, builder.credor(usuario=suprido.user, tipo="PF"))
    resposta = suprido.post(reverse("suprimentos:enviar_prestacao_suprimento_action", args=[suprimento.pk]), {
        "confirma_fidedignidade": "on", "data_devolucao": "2026-02-01",
        "comprovante_devolucao": SimpleUploadedFile("gru.pdf", pdf_bytes(), content_type="application/pdf"),
    })
    assert resposta.status_code == 302
    prestacao = PrestacaoContasSuprimento.objects.get(suprimento=suprimento)
    assert prestacao.status == PrestacaoContasSuprimento.STATUS_ENVIADA

    pagina = pagina_de(revisor)
    arquivo = reverse("pagamentos:arquivo_seguro_detail", args=["suprimento_prestacao", prestacao.pk])
    with pagina.expect_response(lambda r: r.url.endswith(arquivo)) as info:
        pagina.abrir(reverse("suprimentos:revisar_prestacao_detail", args=[prestacao.pk]))

    assert info.value.status == 200, f"O iframe do comprovante respondeu HTTP {info.value.status}"
