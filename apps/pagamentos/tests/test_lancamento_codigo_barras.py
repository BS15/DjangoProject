"""Extração da linha digitável no lançamento bancário (pagamentos.md §12).

A extração saiu da tela de documentos: é no lançamento que a linha digitável é usada.
"""

import uuid

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.urls import reverse

from apps.pagamentos.domain_models import (
    Boleto_Bancario,
    ProcessoStatus,
    StatusChoicesProcesso,
)
from apps.pagamentos.services import codigo_barras
from apps.pagamentos.tests.test_editar_processo_documentos_actions import (
    _add_documento,
    _create_processo,
    _create_tipo_documento,
)

LINHA = "34191790010104351004791020150008291070000010000"
URL = "pagamentos:extrair_codigos_barras_lancamento_action"


@pytest.fixture(autouse=True)
def _sem_redirect_https(settings):
    settings.SECURE_SSL_REDIRECT = False


def _status(nome):
    status, _ = StatusChoicesProcesso.objects.get_or_create(opcao_status__iexact=nome, defaults={"opcao_status": nome})
    return status


@pytest.fixture
def operador(client):
    user = get_user_model().objects.create_user(username=f"op_{uuid.uuid4().hex[:8]}", password="x")
    user.user_permissions.add(
        Permission.objects.get(codename="operador_contas_a_pagar", content_type__app_label="pagamentos")
    )
    client.force_login(user)
    return user


def _processo_na_rodada(client, status=ProcessoStatus.A_PAGAR_AUTORIZADO):
    processo = _create_processo()
    processo.status = _status(status)
    processo.save(update_fields=["status"])
    sessao = client.session
    sessao["processos_lancamento"] = [processo.id]
    sessao.save()
    return processo


@pytest.mark.django_db
def test_extrai_todos_os_boletos_do_processo(client, operador, monkeypatch):
    processo = _processo_na_rodada(client)
    tipo_boleto = _create_tipo_documento("BOLETO BANCÁRIO", processo.tipo_pagamento)
    tipo_outro = _create_tipo_documento("OUTRO", processo.tipo_pagamento)
    _add_documento(processo, tipo_boleto, 1, "boleto1.pdf")
    _add_documento(processo, tipo_boleto, 2, "boleto2.pdf")
    _add_documento(processo, tipo_outro, 3, "contrato.pdf")
    monkeypatch.setattr(codigo_barras, "processar_pdf_boleto", lambda _arquivo: {"codigo_barras": LINHA})

    resposta = client.post(reverse(URL), {"processo_id": processo.id}, follow=True)

    assert resposta.redirect_chain[-1][0] == reverse("pagamentos:lancamento_bancario_list")
    assert "2 código(s) de barras extraído(s)" in resposta.content.decode()
    assert list(Boleto_Bancario.objects.filter(processo=processo).values_list("codigo_barras", flat=True)) == [
        LINHA,
        LINHA,
    ]


@pytest.mark.django_db
def test_contabiliza_falhas_parciais(client, operador, monkeypatch):
    processo = _processo_na_rodada(client)
    tipo_boleto = _create_tipo_documento("BOLETO BANCÁRIO", processo.tipo_pagamento)
    _add_documento(processo, tipo_boleto, 1, "boleto1.pdf")
    _add_documento(processo, tipo_boleto, 2, "boleto2.pdf")
    chamadas = {"n": 0}

    def extrator(_arquivo):
        chamadas["n"] += 1
        if chamadas["n"] == 1:
            return {"codigo_barras": LINHA}
        raise ValueError("PDF inválido")

    monkeypatch.setattr(codigo_barras, "processar_pdf_boleto", extrator)

    html = client.post(reverse(URL), {"processo_id": processo.id}, follow=True).content.decode()

    assert "1 de 2 boleto(s) extraído(s); 1 falha(s)" in html
    assert Boleto_Bancario.objects.filter(processo=processo).count() == 1


@pytest.mark.django_db
def test_sem_boletos_emite_aviso(client, operador):
    processo = _processo_na_rodada(client)
    _add_documento(processo, _create_tipo_documento("OUTRO", processo.tipo_pagamento), 1, "contrato.pdf")

    html = client.post(reverse(URL), {"processo_id": processo.id}, follow=True).content.decode()

    assert "nenhum documento do tipo BOLETO BANCÁRIO" in html


@pytest.mark.django_db
def test_recusa_processo_fora_da_rodada(client, operador, monkeypatch):
    processo = _processo_na_rodada(client)
    outro = _create_processo()
    chamado = []
    monkeypatch.setattr(codigo_barras, "processar_pdf_boleto", lambda _a: chamado.append(1))

    html = client.post(reverse(URL), {"processo_id": outro.id}, follow=True).content.decode()

    assert "fora da rodada de lançamento" in html
    assert chamado == []
    assert processo.id != outro.id


@pytest.mark.django_db
def test_recusa_processo_ja_lancado(client, operador):
    processo = _processo_na_rodada(client, status=ProcessoStatus.LANCADO_AGUARDANDO_COMPROVANTE)

    html = client.post(reverse(URL), {"processo_id": processo.id}, follow=True).content.decode()

    assert "só é permitida em processos autorizados ainda não lançados" in html


@pytest.mark.django_db
def test_painel_oferece_extracao_para_processo_de_boleto(client, operador):
    processo = _processo_na_rodada(client)
    forma = processo.forma_pagamento
    forma.forma_pagamento = f"BOLETO-{uuid.uuid4().hex[:6]}"
    forma.save(update_fields=["forma_pagamento"])

    html = client.get(reverse("pagamentos:lancamento_bancario_list")).content.decode()

    assert reverse(URL) in html
    assert "Extrair código de barras" in html


@pytest.mark.django_db
def test_painel_nao_oferece_extracao_para_pix(client, operador):
    _processo_na_rodada(client)  # forma de pagamento PIX (padrão de _create_processo)

    html = client.get(reverse("pagamentos:lancamento_bancario_list")).content.decode()

    assert reverse(URL) not in html
