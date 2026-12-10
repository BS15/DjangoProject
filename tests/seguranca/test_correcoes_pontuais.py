"""Correções pontuais de segurança: propriedade por vínculo, chave secreta, auditoria no admin,
planilhas, IP real atrás de proxy e valor da diária só pela tabela."""

import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from django.contrib import admin
from django.test import RequestFactory

from apps.pagamentos.domain_models import RegistroAcessoArquivoProcessual
from commons.shared.access_utils import user_is_entity_owner
from commons.shared.planilha import celula_segura
from commons.shared.rede import ip_do_cliente

RAIZ = Path(__file__).resolve().parents[2]


@pytest.mark.django_db
class TestPropriedadePorVinculo:
    def test_email_igual_nao_concede_propriedade(self, builder, persona_factory):
        usuario = persona_factory("dono").user
        credor = builder.credor(email=usuario.email)
        assert not user_is_entity_owner(usuario, SimpleNamespace(credor=credor))

    def test_credor_vinculado_ao_usuario_concede(self, builder, persona_factory):
        usuario = persona_factory("dono").user
        credor = builder.credor(usuario=usuario)
        assert user_is_entity_owner(usuario, SimpleNamespace(credor=credor))

    def test_proprio_usuario_no_campo_concede(self, persona_factory):
        usuario = persona_factory("dono").user
        assert user_is_entity_owner(usuario, SimpleNamespace(solicitante=usuario))


class TestChaveSecreta:
    def _carregar_settings(self, **env):
        ambiente = {k: v for k, v in os.environ.items() if k not in ("SECRET_KEY", "DEBUG")}
        ambiente.update(env, DJANGO_SETTINGS_MODULE="DjangoProject.settings")
        return subprocess.run(
            [sys.executable, "-c", "import django; django.setup()"],
            cwd=RAIZ, env=ambiente, capture_output=True, text=True, check=False,
        )

    @pytest.mark.parametrize("chave", ["", "replace-with-a-real-secret-key", "django-insecure-abc"])
    def test_producao_recusa_chave_ausente_ou_insegura(self, chave):
        # .env do desenvolvedor não pode interferir: python-dotenv não sobrescreve variáveis já definidas.
        resultado = self._carregar_settings(SECRET_KEY=chave, DEBUG="False")
        assert resultado.returncode != 0
        assert "ImproperlyConfigured" in resultado.stderr

    def test_producao_aceita_chave_definida(self):
        resultado = self._carregar_settings(SECRET_KEY="x" * 60 + "chave-aleatoria-de-teste", DEBUG="False")
        assert resultado.returncode == 0, resultado.stderr

    def test_debug_aceita_reserva(self):
        resultado = self._carregar_settings(SECRET_KEY="", DEBUG="True")
        assert resultado.returncode == 0, resultado.stderr


class TestAdminDeAuditoria:
    def test_registro_de_acesso_so_leitura(self):
        modelo_admin = admin.site._registry[RegistroAcessoArquivoProcessual]
        requisicao = RequestFactory().get("/")
        assert not modelo_admin.has_add_permission(requisicao)
        assert not modelo_admin.has_change_permission(requisicao)
        assert not modelo_admin.has_delete_permission(requisicao)

    def test_historico_sem_reverter(self, settings):
        assert settings.SIMPLE_HISTORY_REVERT_DISABLED is True


class TestPlanilha:
    @pytest.mark.parametrize("valor", ["=HYPERLINK(\"x\")", "+1+1", "-2+3", "@SUM(A1)", "\t=1"])
    def test_formula_vira_texto(self, valor):
        assert celula_segura(valor) == "'" + valor

    @pytest.mark.parametrize("valor", ["Credor Ltda", "-12,50", "+1.234,00", 10, None, ""])
    def test_valores_comuns_intactos(self, valor):
        assert celula_segura(valor) == valor


class TestIpDoCliente:
    def _req(self, remoto, xff=None):
        meta = {"REMOTE_ADDR": remoto}
        if xff:
            meta["HTTP_X_FORWARDED_FOR"] = xff
        return RequestFactory().get("/", **meta)

    def test_sem_proxy_configurado_ignora_cabecalho(self, settings):
        settings.PROXIES_CONFIAVEIS = []
        assert ip_do_cliente(self._req("172.18.0.5", "203.0.113.9")) == "172.18.0.5"

    def test_proxy_confiavel_usa_ip_real(self, settings):
        settings.PROXIES_CONFIAVEIS = ["172.16.0.0/12"]
        assert ip_do_cliente(self._req("172.18.0.5", "203.0.113.9")) == "203.0.113.9"

    def test_entrada_forjada_a_esquerda_e_ignorada(self, settings):
        settings.PROXIES_CONFIAVEIS = ["172.16.0.0/12"]
        assert ip_do_cliente(self._req("172.18.0.5", "1.2.3.4, 203.0.113.9")) == "203.0.113.9"

    def test_conexao_direta_nao_le_cabecalho(self, settings):
        settings.PROXIES_CONFIAVEIS = ["172.16.0.0/12"]
        assert ip_do_cliente(self._req("198.51.100.7", "1.2.3.4")) == "198.51.100.7"


@pytest.mark.django_db
class TestFormularioDiaria:
    def _dados(self, beneficiario, proponente, **extra):
        dados = {
            "data_solicitacao": "2026-12-01", "beneficiario": beneficiario.pk, "proponente": proponente.pk,
            "tipo_solicitacao": "INICIAL", "data_saida": "2026-12-10", "data_retorno": "2026-12-11",
            "cidade_origem": "Florianópolis", "cidade_destino": "Joinville", "objetivo": "Reunião",
            "quantidade_diarias": "1.5", "valor_total": "99999.00",
        }
        dados.update(extra)
        return dados

    def _proponente(self, persona_factory):
        return persona_factory("prop", perms=["verbas_indenizatorias.pode_autorizar_diarias"]).user

    def test_formularios_nao_tem_campo_de_valor(self):
        from apps.verbas_indenizatorias.forms import (
            DiariaComSolicitacaoAssinadaForm,
            DiariaForm,
        )

        assert "valor_total" not in DiariaForm().fields
        assert "valor_total" not in DiariaComSolicitacaoAssinadaForm().fields

    def test_valor_enviado_no_post_e_ignorado(self, builder, persona_factory):
        from apps.verbas_indenizatorias.forms import DiariaForm

        proponente = self._proponente(persona_factory)
        form = DiariaForm(self._dados(builder.credor(), proponente))
        assert form.is_valid(), form.errors
        assert form.save(commit=False).valor_total is None

    def test_beneficiario_pessoa_juridica_nao_aparece(self, builder):
        from apps.verbas_indenizatorias.forms import DiariaForm

        pj = builder.credor(tipo="PJ", cpf_cnpj="12345678000199")
        assert not DiariaForm().fields["beneficiario"].queryset.filter(pk=pj.pk).exists()


class TestCoberturaDasBordas:
    def test_usuario_sem_pk_nao_e_dono(self):
        assert not user_is_entity_owner(SimpleNamespace(pk=None), SimpleNamespace(credor=object()))

    def test_ip_invalido_e_redes_invalidas(self, settings):
        settings.PROXIES_CONFIAVEIS = ["nao-e-rede", "172.16.0.0/12"]
        # Cadeia com entrada inválida: volta ao IP da conexão.
        req = RequestFactory().get("/", REMOTE_ADDR="172.18.0.5", HTTP_X_FORWARDED_FOR="lixo")
        assert ip_do_cliente(req) == "172.18.0.5"
        # Cadeia só de proxies confiáveis: volta ao IP da conexão.
        req = RequestFactory().get("/", REMOTE_ADDR="172.18.0.5", HTTP_X_FORWARDED_FOR="172.18.0.9")
        assert ip_do_cliente(req) == "172.18.0.5"

    def test_csv_de_relatorio_neutraliza_formula(self):
        from apps.pagamentos.views.helpers.reports import gerar_csv_relatorio

        processo = SimpleNamespace(
            id=1, n_nota_empenho="=1+1", credor=SimpleNamespace(nome="@SOMA(A1)"), valor_bruto=10,
            valor_liquido=10, rotulo_estado="PAGO", data_pagamento=None,
        )
        conteudo = gerar_csv_relatorio([processo], "processos").content.decode("utf-8-sig")
        assert "'=1+1" in conteudo and "'@SOMA(A1)" in conteudo


@pytest.mark.django_db
class TestApiDiariasIniciais:
    def test_fora_do_backoffice_so_ve_as_proprias(self, builder, persona_factory):
        from datetime import date

        from django.urls import reverse

        from apps.verbas_indenizatorias.models import Diaria

        beneficiario = builder.credor()
        diaria = Diaria.objects.create(
            beneficiario=beneficiario, tipo_solicitacao="INICIAL", data_saida=date(2026, 5, 4),
            data_retorno=date(2026, 5, 5), cidade_origem="FLORIANOPOLIS", cidade_destino="CHAPECO",
            objetivo="Fiscalização",
        )
        url = reverse("verbas_indenizatorias:api_diarias_iniciais_por_beneficiario", args=[beneficiario.pk])
        estranho = persona_factory("estranho")
        assert estranho.client.get(url).json()["diarias"] == []
        beneficiario.usuario = estranho.user
        beneficiario.save()
        assert [d["id"] for d in estranho.client.get(url).json()["diarias"]] == [diaria.pk]
