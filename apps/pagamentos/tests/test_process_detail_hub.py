"""Regressões do Hub de detalhe do processo e dos redirecionamentos dos spokes de edição."""

from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth.models import Permission
from django.urls import reverse

from apps.pagamentos.domain_models import ProcessoStatus
from apps.retencoes.models import CodigosImposto, RetencaoImposto


def _grant(user, *codenames):
    perms = Permission.objects.filter(codename__in=codenames, content_type__app_label="pagamentos")
    assert perms.count() == len(codenames)
    user.user_permissions.add(*perms)


@pytest.fixture(autouse=True)
def _sem_redirect_https(settings):
    # Com DEBUG=False o settings liga SECURE_SSL_REDIRECT; o client de teste usa http.
    settings.SECURE_SSL_REDIRECT = False


@pytest.fixture
def operador(user_factory):
    user = user_factory("operador")
    _grant(user, "pode_visualizar_processos_pagamento", "pode_editar_processos_pagamento")
    return user


@pytest.mark.django_db
def test_botao_editar_aponta_para_hub_de_edicao(client, operador, processo_factory):
    processo = processo_factory()
    client.force_login(operador)

    response = client.get(reverse("pagamentos:process_detail", kwargs={"pk": processo.id}))

    assert response.status_code == 200
    content = response.content.decode()
    url_edicao = reverse("pagamentos:processo_edit_detail", kwargs={"pk": processo.id})
    assert f'href="{url_edicao}"' in content


@pytest.mark.django_db
def test_hub_exibe_retencoes_do_processo(client, operador, processo_factory, add_nota_fiscal):
    processo = processo_factory()
    nota = add_nota_fiscal(processo, atestada=True)
    codigo = CodigosImposto.objects.create(codigo="1708", regra_competencia="emissao")
    RetencaoImposto.objects.create(
        nota_fiscal=nota,
        codigo=codigo,
        valor=Decimal("12.34"),
        competencia=date(2026, 4, 1),
    )
    client.force_login(operador)

    response = client.get(reverse("pagamentos:process_detail", kwargs={"pk": processo.id}))

    content = response.content.decode()
    assert "Retenções" in content
    assert "1708" in content
    assert "12.34" in content or "12,34" in content
    assert "Sem retenções." not in content


@pytest.mark.django_db
def test_hub_sem_retencoes_exibe_estado_vazio(client, operador, processo_factory):
    processo = processo_factory()
    client.force_login(operador)

    response = client.get(reverse("pagamentos:process_detail", kwargs={"pk": processo.id}))

    assert "Sem retenções." in response.content.decode()


@pytest.mark.django_db
@pytest.mark.parametrize("rota", ["processo_capa_detail", "processo_pendencias_detail"])
def test_spoke_em_status_somente_documentos_redireciona_para_spoke_de_documentos(
    client, operador, processo_factory, rota
):
    processo = processo_factory(status=ProcessoStatus.PAGO_EM_CONFERENCIA)
    client.force_login(operador)

    response = client.get(reverse(f"pagamentos:{rota}", kwargs={"pk": processo.id}))

    destino = reverse("pagamentos:processo_documentos_detail", kwargs={"pk": processo.id})
    assert response.status_code == 302
    assert response.url == destino

    seguido = client.get(response.url)
    assert seguido.status_code == 200
