"""Download do processo integral arquivado pelo download seguro (não mais por /media/ direto)."""

import pytest
from django.contrib.auth.models import Permission
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _ambiente(settings, tmp_path):
    settings.SECURE_SSL_REDIRECT = False
    settings.MEDIA_ROOT = str(tmp_path / "media")


@pytest.fixture
def processo_arquivado(processo_factory):
    processo = processo_factory()
    processo.arquivo_final = SimpleUploadedFile("integral.pdf", b"%PDF-1.4 x", content_type="application/pdf")
    processo.save(update_fields=["arquivo_final"])
    return processo


def _url(processo):
    return reverse("pagamentos:arquivo_seguro_detail", args=["processo_arquivo_final", processo.id])


def test_quem_arquiva_baixa_via_x_accel(client, user_factory, processo_arquivado):
    user = user_factory("arquivista")
    user.user_permissions.add(Permission.objects.get(codename="pode_arquivar", content_type__app_label="pagamentos"))
    client.force_login(user)
    resposta = client.get(_url(processo_arquivado))
    assert resposta.status_code == 200
    assert resposta["X-Accel-Redirect"].startswith("/media/")
    assert "integral" in resposta["Content-Disposition"]


def test_usuario_sem_vinculo_e_negado(client, user_factory, processo_arquivado):
    client.force_login(user_factory("curioso"))
    assert client.get(_url(processo_arquivado)).status_code == 403


def test_processo_sem_arquivo_final_e_404(client, user_factory, processo_factory):
    user = user_factory("arquivista2")
    user.user_permissions.add(Permission.objects.get(codename="pode_arquivar", content_type__app_label="pagamentos"))
    client.force_login(user)
    assert client.get(_url(processo_factory())).status_code == 404


def test_lista_de_arquivados_nao_expoe_media(client, user_factory, processo_arquivado):
    from django.template import Context, Template

    from apps.pagamentos.ui import ARQUIVADOS

    html = Template("{% load ui_listas %}{% lista_linhas spec itens %}").render(
        Context({"spec": ARQUIVADOS, "itens": [processo_arquivado]})
    )
    assert _url(processo_arquivado) in html
    assert "/media/" not in html
