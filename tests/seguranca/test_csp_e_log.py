"""Content-Security-Policy em modo report-only, relatório de violação e logging de segurança."""

import logging

import pytest
from django.test import Client


@pytest.mark.django_db
class TestCsp:
    def test_politica_report_only_em_toda_pagina(self):
        resposta = Client().get("/accounts/login/")
        politica = resposta.headers["Content-Security-Policy-Report-Only"]
        assert "default-src 'self'" in politica
        assert "object-src 'none'" in politica
        assert "report-uri /csp-relatorio/" in politica
        assert "Content-Security-Policy" not in resposta.headers  # nada bloqueado ainda

    def test_relatorio_registrado_no_log_sem_login(self, caplog):
        corpo = '{"csp-report": {"violated-directive": "script-src", "blocked-uri": "inline", "document-uri": "/x/"}}'
        with caplog.at_level(logging.WARNING, logger="commons.csp"):
            resposta = Client().post("/csp-relatorio/", data=corpo, content_type="application/csp-report")
        assert resposta.status_code == 204
        assert "csp_violacao diretiva=script-src bloqueado=inline pagina=/x/" in caplog.text

    def test_relatorio_invalido(self):
        resposta = Client().post("/csp-relatorio/", data="nao-json", content_type="application/csp-report")
        assert resposta.status_code == 400

    def test_relatorio_so_por_post(self):
        assert Client().get("/csp-relatorio/").status_code == 405


def test_logging_configurado(settings):
    assert settings.LOGGING["root"]["handlers"] == ["console"]
    for nome in ("django.security", "django.request", "axes", "apps", "commons"):
        assert nome in settings.LOGGING["loggers"]
