"""``reordenar_documentos``: ordem 1..n sem lacunas/empates após gravar o editor."""

import pytest
from django.urls import reverse

from apps.pagamentos.tests.test_editar_processo_documentos_actions import (
    _add_documento,
    _create_backoffice_user,
    _create_processo,
    _create_tipo_documento,
)
from commons.shared.document_services import reordenar_documentos

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _media(settings, tmp_path):
    settings.MEDIA_ROOT = str(tmp_path / "media")


def _ordem(processo):
    return list(processo.documentos.order_by("ordem").values_list("arquivo", "ordem"))


def test_fecha_lacunas_e_desempata_por_id():
    processo = _create_processo()
    tipo = _create_tipo_documento("OUTRO", processo.tipo_pagamento)
    a = _add_documento(processo, tipo, 3, "a.pdf")
    b = _add_documento(processo, tipo, 3, "b.pdf")
    c = _add_documento(processo, tipo, 7, "c.pdf")

    assert reordenar_documentos(processo.documentos) == 3
    numeros = {d.pk: d.ordem for d in processo.documentos.all()}
    assert numeros == {a.pk: 1, b.pk: 2, c.pk: 3}
    assert reordenar_documentos(processo.documentos) == 0  # idempotente


def test_excluir_no_editor_nao_deixa_lacuna(client):
    processo = _create_processo()
    tipo = _create_tipo_documento("OUTRO", processo.tipo_pagamento)
    docs = [_add_documento(processo, tipo, i, f"d{i}.pdf") for i in (1, 2, 3)]
    client.force_login(_create_backoffice_user())

    dados = {
        "documento-TOTAL_FORMS": "3",
        "documento-INITIAL_FORMS": "3",
        "documento-MIN_NUM_FORMS": "0",
        "documento-MAX_NUM_FORMS": "1000",
        "next": "",
    }
    for i, doc in enumerate(docs):
        dados.update({f"documento-{i}-id": str(doc.id), f"documento-{i}-tipo": str(tipo.id),
                      f"documento-{i}-ordem": str(i + 1)})
    dados["documento-0-DELETE"] = "on"

    resposta = client.post(
        reverse("pagamentos:editar_processo_documentos_action", kwargs={"pk": processo.id}), data=dados, secure=True
    )
    assert resposta.status_code == 302
    assert [o for _, o in _ordem(processo)] == [1, 2]
    assert processo.documentos.get(ordem=1).pk == docs[1].pk
