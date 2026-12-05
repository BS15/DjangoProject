import pytest
from django.contrib.auth.models import Permission
from django.urls import reverse


@pytest.mark.django_db
def test_contas_a_pagar_e_comprovantes_render_com_rotas_validas(
    client,
    user_factory,
):
    user = user_factory("operador")
    permissions = Permission.objects.filter(
        content_type__app_label="pagamentos",
        codename__in=["operador_contas_a_pagar", "pode_autorizar_pagamento"],
    )
    user.user_permissions.add(*permissions)
    client.force_login(user)

    response = client.get(reverse("pagamentos:contas_a_pagar_list"), secure=True)

    assert response.status_code == 200
    assert reverse("pagamentos:painel_autorizacao").encode() in response.content
    assert reverse("pagamentos:painel_comprovantes").encode() in response.content

    response = client.get(reverse("pagamentos:painel_comprovantes"), secure=True)

    assert response.status_code == 200
    assert reverse("pagamentos:api_fatiar_comprovantes").encode() in response.content
    assert reverse("pagamentos:api_vincular_comprovantes").encode() in response.content
