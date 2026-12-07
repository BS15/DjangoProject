"""Spoke único de documentos de reembolso/jeton/auxílio (editor padrão)."""

from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth.models import Permission
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.pagamentos.domain_models import TiposDocumento, TiposPagamento
from apps.verbas_indenizatorias.models import DocumentoJeton, Jeton
from commons.workflow.carga import posicionar

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _ambiente(settings, tmp_path):
    settings.SECURE_SSL_REDIRECT = False
    settings.MEDIA_ROOT = str(tmp_path / "media")


@pytest.fixture
def tipo_doc(db):
    tipo_pagamento, _ = TiposPagamento.objects.get_or_create(tipo_pagamento="VERBAS INDENIZATÓRIAS")
    return TiposDocumento.objects.create(tipo_documento="COMPROVANTE", tipo_pagamento=tipo_pagamento, ativo=True)


@pytest.fixture
def jeton(credor_pf):
    jeton = Jeton.objects.create(
        beneficiario=credor_pf, numero_sequencial="J-DOC", reuniao="2026/1",
        data_evento=date(2026, 4, 1), valor_total=Decimal("500.00"),
    )
    return jeton


@pytest.fixture
def gestor(user_factory):
    user = user_factory("gestor_jeton")
    user.user_permissions.add(
        Permission.objects.get(codename="pode_gerenciar_jetons", content_type__app_label="verbas_indenizatorias")
    )
    return user


def _pdf(nome, pdf_bytes):
    return SimpleUploadedFile(nome, pdf_bytes, content_type="application/pdf")


def _doc(jeton, tipo, ordem, pdf_bytes, nome):
    return DocumentoJeton.objects.create(jeton=jeton, tipo=tipo, ordem=ordem, arquivo=_pdf(nome, pdf_bytes))


def _post(client, jeton, dados, arquivos=None):
    base = {
        "documento-TOTAL_FORMS": "0", "documento-INITIAL_FORMS": "0",
        "documento-MIN_NUM_FORMS": "0", "documento-MAX_NUM_FORMS": "1000",
    }
    base.update(dados)
    base.update(arquivos or {})
    return client.post(reverse("verbas_indenizatorias:jeton_documentos_action", args=[jeton.id]), data=base)


def test_editor_renderiza_com_miniaturas_e_link_seguro(client, gestor, jeton, tipo_doc, pdf_bytes):
    doc = _doc(jeton, tipo_doc, 1, pdf_bytes, "ata.pdf")
    client.force_login(gestor)
    html = client.get(reverse("verbas_indenizatorias:jeton_documentos_detail", args=[jeton.id])).content.decode()
    assert 'id="doc-editor-documento"' in html
    assert "data-miniatura" in html
    assert reverse("pagamentos:arquivo_seguro_detail", args=["verba_jeton_doc", doc.id]) in html
    assert "new DocumentoFormsetManager('documento')" in html


def test_upload_reordenacao_e_exclusao_numa_gravacao(client, gestor, jeton, tipo_doc, pdf_bytes):
    a = _doc(jeton, tipo_doc, 1, pdf_bytes, "a.pdf")
    b = _doc(jeton, tipo_doc, 2, pdf_bytes, "b.pdf")
    c = _doc(jeton, tipo_doc, 3, pdf_bytes, "c.pdf")
    client.force_login(gestor)
    dados = {
        "documento-TOTAL_FORMS": "4", "documento-INITIAL_FORMS": "3",
        # b passa para o topo, a é excluído, c fica depois do novo
        "documento-0-id": str(a.id), "documento-0-tipo": str(tipo_doc.id), "documento-0-ordem": "9",
        "documento-0-DELETE": "on",
        "documento-1-id": str(b.id), "documento-1-tipo": str(tipo_doc.id), "documento-1-ordem": "1",
        "documento-2-id": str(c.id), "documento-2-tipo": str(tipo_doc.id), "documento-2-ordem": "3",
        "documento-3-tipo": str(tipo_doc.id), "documento-3-ordem": "2",
    }
    resposta = _post(client, jeton, dados, {"documento-3-arquivo": _pdf("novo.pdf", pdf_bytes)})
    assert resposta.status_code == 302
    assert resposta["Location"] == reverse("verbas_indenizatorias:jeton_detail", args=[jeton.id])
    ordem = list(jeton.documentos.order_by("ordem").values_list("ordem", "arquivo"))
    assert [o for o, _ in ordem] == [1, 2, 3]
    assert "b" in ordem[0][1] and "novo" in ordem[1][1] and "c" in ordem[2][1]
    assert not DocumentoJeton.objects.filter(pk=a.pk).exists()


def test_fora_do_rascunho_fica_somente_leitura_e_recusa_gravacao(client, gestor, jeton, tipo_doc, pdf_bytes):
    _doc(jeton, tipo_doc, 1, pdf_bytes, "a.pdf")
    posicionar(jeton, "solicitada")
    client.force_login(gestor)
    html = client.get(reverse("verbas_indenizatorias:jeton_documentos_detail", args=[jeton.id])).content.decode()
    assert "somente leitura" in html
    assert "new DocumentoFormsetManager" not in html

    resposta = _post(client, jeton, {"documento-TOTAL_FORMS": "1", "documento-0-tipo": str(tipo_doc.id)},
                     {"documento-0-arquivo": _pdf("x.pdf", pdf_bytes)})
    assert resposta.status_code == 302
    assert jeton.documentos.count() == 1


def test_sem_permissao_da_verba_e_negado(client, user_factory, jeton):
    client.force_login(user_factory("curioso"))
    url = reverse("verbas_indenizatorias:jeton_documentos_detail", args=[jeton.id])
    assert client.get(url).status_code == 403


def test_gestor_de_jeton_nao_edita_documentos_de_auxilio(client, gestor, jeton):
    client.force_login(gestor)
    assert client.get(reverse("verbas_indenizatorias:auxilio_documentos_detail", args=[jeton.id])).status_code == 403


def test_arquivo_nao_permitido_volta_com_erro(client, gestor, jeton, tipo_doc):
    client.force_login(gestor)
    resposta = _post(
        client, jeton, {"documento-TOTAL_FORMS": "1", "documento-0-tipo": str(tipo_doc.id), "documento-0-ordem": "1"},
        {"documento-0-arquivo": SimpleUploadedFile("x.pdf", b"not a pdf at all", content_type="application/pdf")},
    )
    assert resposta.status_code == 400
    assert jeton.documentos.count() == 0


def test_hub_do_jeton_lista_documentos_e_leva_ao_editor(client, gestor, jeton, tipo_doc, pdf_bytes):
    _doc(jeton, tipo_doc, 1, pdf_bytes, "ata_reuniao.pdf")
    client.force_login(gestor)
    html = client.get(reverse("verbas_indenizatorias:jeton_detail", args=[jeton.id])).content.decode()
    assert reverse("verbas_indenizatorias:jeton_documentos_detail", args=[jeton.id]) in html
    assert "ata_reuniao" in html
