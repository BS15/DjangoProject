"""Regressões do painel de importação em lote de cadastros."""

import pytest
from django.contrib.auth.models import Permission
from django.urls import reverse


@pytest.fixture(autouse=True)
def _sem_redirect_https(settings):
    # Com DEBUG=False o settings liga SECURE_SSL_REDIRECT; o client de teste usa http.
    settings.SECURE_SSL_REDIRECT = False


@pytest.fixture
def operador(django_user_model):
    user = django_user_model.objects.create_user(username="operador_import", password="x")
    user.user_permissions.add(
        Permission.objects.get(codename="operador_contas_a_pagar", content_type__app_label="pagamentos")
    )
    return user


@pytest.mark.django_db
def test_download_template_csv_credores(client, operador):
    client.force_login(operador)

    response = client.get(reverse("cadastros:template_csv_credores"))

    assert response.status_code == 200
    assert response["Content-Type"] == "text/csv"
    assert response.content.decode().splitlines()[0].startswith("NOME,CPF_CNPJ")


@pytest.mark.django_db
def test_importar_contas_fixas_informa_indisponibilidade_sem_erro_500(client, operador):
    client.force_login(operador)

    response = client.post(reverse("cadastros:importacao_siscac_detail"), {"importar_contas": "1"})

    assert response.status_code == 200
    assert response.context["tipo_importacao"] == "Contas Fixas"
    assert response.context["resultados"]["sucessos"] == 0
    assert "não está disponível" in response.context["resultados"]["erros"][0]
