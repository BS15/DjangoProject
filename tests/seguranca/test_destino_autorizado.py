"""Destino do pagamento congelado na autorização: lançar exige o mesmo destino que o ordenador autorizou."""

import pytest

from apps.pagamentos.domain_models import EstadoProcesso as S
from commons.workflow.api import get_workflow

pytestmark = pytest.mark.django_db


def _autorizado(builder, personas):
    processo = builder.em_status(S.A_PAGAR_ENVIADO_PARA_AUTORIZACAO)
    processo.credor.chave_pix = "pix-original@exemplo.org"
    processo.credor.save()
    processo.transicionar("autorizar", personas["ordenador"].user)
    processo.refresh_from_db()
    return processo


def _erros_destino(processo):
    return [e for e in get_workflow(processo).verificar(processo, "lancar") if "destino do pagamento mudou" in e]


def test_autorizar_congela_o_destino(builder, personas):
    processo = _autorizado(builder, personas)
    assert processo.destino_autorizado["tipo"] == "Chave PIX"
    assert processo.destino_autorizado["valor"] == "pix-original@exemplo.org"
    assert processo.destino_autorizado_em is not None


def test_mesmo_destino_libera_o_lancamento(builder, personas):
    assert _erros_destino(_autorizado(builder, personas)) == []


def test_chave_pix_trocada_depois_da_autorizacao_bloqueia_o_lancamento(builder, personas):
    processo = _autorizado(builder, personas)
    processo.credor.chave_pix = "outra-chave@exemplo.org"
    processo.credor.save()
    processo.refresh_from_db()
    assert _erros_destino(processo)


def test_nova_autorizacao_aceita_o_novo_destino(builder, personas):
    processo = _autorizado(builder, personas)
    processo.credor.chave_pix = "outra-chave@exemplo.org"
    processo.credor.save()
    processo.transicionar("revogar_autorizacao", personas["ordenador"].user, justificativa="nova chave")
    processo.transicionar("enviar_para_autorizacao", personas["operador"].user)
    processo.transicionar("autorizar", personas["ordenador"].user)
    processo.refresh_from_db()
    assert processo.destino_autorizado["valor"] == "outra-chave@exemplo.org"
    assert _erros_destino(processo) == []


def test_api_de_lancamento_sinaliza_destino_divergente(builder, personas, client):
    processo = _autorizado(builder, personas)
    processo.credor.chave_pix = "outra-chave@exemplo.org"
    processo.credor.save()
    client.force_login(personas["operador"].user)
    resposta = client.post("/api/detalhes-pagamento/", data={"ids": [processo.id]}, content_type="application/json")
    if resposta.status_code == 404:
        from django.urls import reverse

        resposta = client.post(reverse("pagamentos:api_detalhes_pagamento"), data={"ids": [processo.id]},
                               content_type="application/json")
    item = resposta.json()["dados"][0]
    assert item["destino_divergente"] is True
    assert item["destino_autorizado"] == "pix-original@exemplo.org"


def test_revogar_autorizacao_aparece_para_o_ordenador(builder, personas):
    from apps.pagamentos.views.fluxo_generico import acoes_do_usuario

    processo = _autorizado(builder, personas)
    assert "revogar_autorizacao" in {t.codigo for t in acoes_do_usuario(processo, personas["ordenador"].user)}
    assert "revogar_autorizacao" not in {t.codigo for t in acoes_do_usuario(processo, personas["operador"].user)}


def test_termo_de_autorizacao_lista_todos_os_codigos_de_barras(builder, personas):
    import io

    from django.core.files.base import ContentFile
    from pypdf import PdfReader

    from apps.pagamentos.domain_models.documentos import BoletoBancario
    from apps.pagamentos.pdf_generators import FLUXO_DOCUMENT_REGISTRY
    from commons.shared.pdf_tools import gerar_documento_pdf
    from tests.conftest import pdf_bytes

    processo = builder.em_status(S.A_PAGAR_ENVIADO_PARA_AUTORIZACAO, forma="BOLETO")
    codigos = ["23793381286000000012345678901234567890123456", "34191790010104351004791020150008291070026000"]
    for i, codigo in enumerate(codigos):
        BoletoBancario.objects.create(
            processo=processo, tipo=builder.tipo_documento("BOLETO"), ordem=10 + i, codigo_barras=codigo,
            arquivo=ContentFile(pdf_bytes(), name=f"boleto{i}.pdf"),
        )
    processo.transicionar("autorizar", personas["ordenador"].user)
    processo.refresh_from_db()
    assert processo.destino_autorizado["codigos_barras"] == codigos

    texto = "".join(p.extract_text() for p in PdfReader(io.BytesIO(gerar_documento_pdf("autorizacao", processo, FLUXO_DOCUMENT_REGISTRY))).pages)
    assert all(codigo in texto.replace(" ", "").replace("\n", "") for codigo in codigos)
