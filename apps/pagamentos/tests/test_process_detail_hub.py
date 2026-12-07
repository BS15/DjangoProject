"""Regressões do Hub de detalhe do processo e dos redirecionamentos dos spokes de edição."""

import re
from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth.models import Permission
from django.urls import reverse

from apps.pagamentos.domain_models import EstadoProcesso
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


def _spokes_exibidos(response):
    return set(re.findall(r'data-spoke="([a-z]+)"', response.content.decode()))


@pytest.fixture
def leitor(user_factory):
    user = user_factory("leitor")
    _grant(user, "pode_visualizar_processos_pagamento")
    return user


@pytest.fixture
def operador_completo(user_factory):
    user = user_factory("opcompleto")
    _grant(
        user,
        "pode_visualizar_processos_pagamento",
        "pode_editar_processos_pagamento",
        "operador_contas_a_pagar",
    )
    return user


@pytest.mark.django_db
def test_rota_legada_do_hub_de_edicao_redireciona_para_hub_unico(client, operador, processo_factory):
    processo = processo_factory()
    client.force_login(operador)

    response = client.get(reverse("pagamentos:processo_edit_detail", kwargs={"pk": processo.id}))

    assert response.status_code == 302
    assert response.url == reverse("pagamentos:process_detail", kwargs={"pk": processo.id})


@pytest.mark.django_db
def test_rota_legada_exige_permissao_de_edicao(client, leitor, processo_factory):
    processo = processo_factory()
    client.force_login(leitor)

    response = client.get(reverse("pagamentos:processo_edit_detail", kwargs={"pk": processo.id}))

    assert response.status_code == 403


@pytest.mark.django_db
def test_hub_sem_permissao_de_edicao_nao_exibe_spokes(client, leitor, processo_factory):
    processo = processo_factory()
    client.force_login(leitor)

    response = client.get(reverse("pagamentos:process_detail", kwargs={"pk": processo.id}))

    assert response.status_code == 200
    assert _spokes_exibidos(response) == set()
    assert "Gerenciar" not in response.content.decode()


@pytest.mark.django_db
def test_hub_em_edicao_livre_exibe_todos_os_spokes(client, operador_completo, processo_factory):
    processo = processo_factory(status=EstadoProcesso.AGUARDANDO_LIQUIDACAO)
    client.force_login(operador_completo)

    response = client.get(reverse("pagamentos:process_detail", kwargs={"pk": processo.id}))

    assert _spokes_exibidos(response) == {
        "capa", "documentos", "pendencias", "fiscais", "contingencia", "cancelar",
    }


@pytest.mark.django_db
def test_hub_editor_sem_perfil_operador_nao_ve_contingencia_nem_cancelamento(client, operador, processo_factory):
    processo = processo_factory()
    client.force_login(operador)

    response = client.get(reverse("pagamentos:process_detail", kwargs={"pk": processo.id}))

    assert _spokes_exibidos(response) == {"capa", "documentos", "pendencias", "fiscais"}


@pytest.mark.django_db
def test_hub_em_status_somente_documentos_exibe_apenas_documentos(client, operador_completo, processo_factory):
    processo = processo_factory(status=EstadoProcesso.PAGO_EM_CONFERENCIA)
    client.force_login(operador_completo)

    response = client.get(reverse("pagamentos:process_detail", kwargs={"pk": processo.id}))

    assert _spokes_exibidos(response) == {"documentos", "contingencia", "cancelar"}
    assert 'data-hub-aviso="somente-documentos"' in response.content.decode()


@pytest.mark.django_db
def test_hub_em_status_bloqueado_nao_exibe_edicao(client, operador_completo, processo_factory):
    processo = processo_factory(status=EstadoProcesso.ARQUIVADO)
    client.force_login(operador_completo)

    response = client.get(reverse("pagamentos:process_detail", kwargs={"pk": processo.id}))

    # Arquivado é estado final: o fluxo não oferece "cancelar" a partir dele (o serviço recusaria).
    assert _spokes_exibidos(response) == {"contingencia"}
    assert 'data-hub-aviso="bloqueado"' in response.content.decode()


@pytest.mark.django_db
def test_hub_de_processo_cancelado_nao_oferece_cancelamento(client, operador_completo, processo_factory):
    processo = processo_factory(status=EstadoProcesso.CANCELADO_ANULADO)
    client.force_login(operador_completo)

    response = client.get(reverse("pagamentos:process_detail", kwargs={"pk": processo.id}))

    assert _spokes_exibidos(response) == {"contingencia"}


@pytest.mark.django_db
def test_hub_de_verbas_aponta_para_editor_de_verbas(client, operador_completo, processo_factory):
    processo = processo_factory(tipo_pagamento_nome="VERBAS")
    processo.tipo_pagamento.tipo_pagamento = "VERBAS INDENIZATÓRIAS"
    processo.tipo_pagamento.save()
    client.force_login(operador_completo)

    response = client.get(reverse("pagamentos:process_detail", kwargs={"pk": processo.id}))

    assert _spokes_exibidos(response) == {"verbas", "contingencia", "cancelar"}
    url_verbas = reverse("verbas_indenizatorias:processo_verbas_detail", kwargs={"pk": processo.id})
    assert f'href="{url_verbas}"' in response.content.decode()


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
    processo = processo_factory(status=EstadoProcesso.PAGO_EM_CONFERENCIA)
    client.force_login(operador)

    response = client.get(reverse(f"pagamentos:{rota}", kwargs={"pk": processo.id}))

    destino = reverse("pagamentos:processo_documentos_detail", kwargs={"pk": processo.id})
    assert response.status_code == 302
    assert response.url == destino

    seguido = client.get(response.url)
    assert seguido.status_code == 200
