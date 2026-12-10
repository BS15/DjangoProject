"""Autenticação: limite de tentativas de login e expiração da sessão."""

import pytest
from django.contrib.auth import get_user_model
from django.test import Client
from django.urls import reverse


@pytest.fixture
def axes_ligado(settings):
    settings.AXES_ENABLED = True
    settings.AXES_FAILURE_LIMIT = 3
    from axes.handlers.proxy import AxesProxyHandler

    AxesProxyHandler.implementation = None  # recarrega o handler com o setting atual
    yield
    AxesProxyHandler.implementation = None


@pytest.fixture
def usuario(db):
    return get_user_model().objects.create_user(username="fulano", password="senha-correta-123")


def _tentar(cliente, senha, ip="203.0.113.10"):
    return cliente.post(
        reverse("login"), {"username": "fulano", "password": senha}, REMOTE_ADDR=ip,
    )


@pytest.mark.django_db
class TestLimiteDeTentativas:
    def test_bloqueia_apos_limite_mesmo_com_senha_certa(self, axes_ligado, usuario):
        cliente = Client()
        for _ in range(3):
            _tentar(cliente, "errada")
        resposta = _tentar(cliente, "senha-correta-123")
        assert resposta.status_code == 429
        assert "bloqueado" in resposta.content.decode().lower()
        assert "_auth_user_id" not in cliente.session

    def test_outro_ip_nao_fica_bloqueado(self, axes_ligado, usuario):
        cliente = Client()
        for _ in range(3):
            _tentar(cliente, "errada")
        resposta = _tentar(Client(), "senha-correta-123", ip="198.51.100.20")
        assert resposta.status_code == 302

    def test_sucesso_zera_contagem(self, axes_ligado, usuario):
        cliente = Client()
        for _ in range(2):
            _tentar(cliente, "errada")
        assert _tentar(cliente, "senha-correta-123").status_code == 302
        cliente.logout()
        for _ in range(2):
            _tentar(cliente, "errada")
        assert _tentar(cliente, "senha-correta-123").status_code == 302


def test_sessao_expira_por_inatividade(settings):
    assert settings.SESSION_COOKIE_AGE <= 8 * 3600
    assert settings.SESSION_SAVE_EVERY_REQUEST is True
    assert settings.SESSION_EXPIRE_AT_BROWSER_CLOSE is True
