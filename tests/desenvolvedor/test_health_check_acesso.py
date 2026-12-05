"""Diagnóstico de integrações: restrito a superusuário (BUG-057)."""

import pytest
from django.test import Client
from django.urls import reverse

# Rotas montadas apenas com DEBUG=True; o URLconf de teste as monta explicitamente.
pytestmark = [pytest.mark.django_db, pytest.mark.urls("tests.desenvolvedor.urls_debug")]


def _url(nome):
    return reverse(f"desenvolvedor:{nome}")


@pytest.mark.parametrize("nome", ["api_saude_conexoes", "api_saude_autentique"])
def test_staff_sem_superusuario_recebe_403(nome, django_user_model):
    staff = django_user_model.objects.create_user("staff_hc", password="x", is_staff=True)
    client = Client()
    client.force_login(staff)
    assert client.get(_url(nome)).status_code == 403


def test_superusuario_acessa(django_user_model, monkeypatch):
    from apps.desenvolvedor import health_check_views

    monkeypatch.setattr(health_check_views, "AUTENTIQUE_API_TOKEN", "")  # sem rede: token ausente
    admin = django_user_model.objects.create_superuser("root_hc", "r@ex.com", "x")
    client = Client()
    client.force_login(admin)
    resposta = client.get(_url("api_saude_conexoes"))
    assert resposta.status_code == 503  # banco ok, Autentique sem token
    assert resposta.json()["checks"]["database"]["connected"] is True
