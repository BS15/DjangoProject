"""Componente ``{% documentos %}`` (commons/templatetags/ui_documentos.py)."""

import re
from types import SimpleNamespace

import pytest
from django.contrib.auth.models import Permission
from django.core.paginator import Paginator
from django.template import Context, Template, TemplateSyntaxError
from django.test import RequestFactory
from django.urls import reverse

from commons.templatetags.ui_documentos import nome_arquivo, ordenar_documentos


@pytest.fixture(autouse=True)
def _sem_redirect_https(settings):
    settings.SECURE_SSL_REDIRECT = False


def _render(template_code, **ctx):
    request = RequestFactory().get("/processo/1/", {"pend_page": "2"})
    return Template("{% load ui_documentos %}" + template_code).render(Context({"request": request, **ctx}))


def _doc(pk, ordem, nome="documentos/2026/a.pdf", tipo="NOTA FISCAL"):
    return SimpleNamespace(pk=pk, id=pk, ordem=ordem, tipo=tipo, arquivo=SimpleNamespace(name=nome))


def test_nome_arquivo_remove_pastas_de_upload():
    assert nome_arquivo("documentos/2026/12/nota.pdf") == "nota.pdf"
    assert nome_arquivo("nota.pdf") == "nota.pdf"
    assert nome_arquivo("") == ""
    assert nome_arquivo(None) == ""


def test_ordem_canonica_em_lista_usa_ordem_e_desempata_por_id():
    docs = [_doc(5, 2), _doc(3, 1), _doc(1, 2)]
    assert [d.pk for d in ordenar_documentos(docs)] == [3, 1, 5]


def test_modo_invalido_e_recusado():
    with pytest.raises(TemplateSyntaxError):
        _render('{% documentos docs "processo" modo="grade" %}', docs=[])


def test_modo_revisao_liga_visualizador_e_linhas_na_ordem():
    html = _render(
        '{% documentos docs "processo" modo="revisao" prefixo="rv" url_edicao="/editar/" %}',
        docs=[_doc(7, 2, "documentos/b.pdf"), _doc(8, 1, "documentos/a.pdf")],
    )
    assert 'id="document-preview-widget-rv"' in html
    assert 'data-doc-lista="rv"' in html
    assert "DocumentoPreviewWidget.iniciar('rv')" in html
    assert 'href="/editar/"' in html
    urls = re.findall(r'data-doc-url="([^"]+)"', html)
    assert urls == [
        reverse("pagamentos:arquivo_seguro_detail", args=["processo", 8]),
        reverse("pagamentos:arquivo_seguro_detail", args=["processo", 7]),
    ]
    # Nome exibido sem a pasta de upload.
    assert ">a.pdf<" in html


def test_modo_lista_nao_tem_visualizador():
    html = _render('{% documentos docs "verba_reembolso_doc" modo="lista" vazio="Sem nada." %}', docs=[])
    assert "document-preview-widget" not in html
    assert "Sem nada." in html


def test_modo_hub_pagina_por_htmx_preservando_outros_parametros():
    docs = [_doc(i, i) for i in range(1, 11)]
    pagina = Paginator(docs, 8).get_page(1)
    html = _render('{% documentos pagina "processo" modo="hub" prefixo="hub" %}', pagina=pagina)
    assert 'id="documentos-hub"' in html
    assert 'hx-select="#documentos-hub"' in html
    proxima = re.search(r'hx-get="([^"]+)"', html).group(1)
    assert "docs_page=2" in proxima
    assert "pend_page=2" in proxima
    assert "Página 1 de 2" in html


@pytest.mark.django_db
def test_hub_do_processo_exibe_link_seguro_dos_documentos(
    client, user_factory, processo_factory, add_documento_processo
):
    """Regressão: o hub usava ``doc.documento`` (campo inexistente) e nunca mostrava o link."""
    user = user_factory("leitor_docs")
    user.user_permissions.add(
        *Permission.objects.filter(
            codename="pode_visualizar_processos_pagamento", content_type__app_label="pagamentos"
        )
    )
    processo = processo_factory()
    doc = add_documento_processo(processo, tipo_nome="NOTA FISCAL", nome_arquivo="nf_hub.pdf")
    client.force_login(user)

    html = client.get(reverse("pagamentos:process_detail", kwargs={"pk": processo.id})).content.decode()

    url_segura = reverse("pagamentos:arquivo_seguro_detail", args=["processo", doc.id])
    assert f'href="{url_segura}"' in html
    assert "nf_hub" in html
