"""Tramitação da diária, da solicitação à prestação de contas, com o papel de cada etapa.

Cada etapa é executada pela tela, pelo usuário que a faz no dia a dia (grupos do ``setup_headstart``),
e cada uma confere que quem não tem o papel é barrado.

| Etapa                           | Quem                                    | Permissão / guarda                          |
|---------------------------------|-----------------------------------------|---------------------------------------------|
| Cadastro e solicitação          | qualquer funcionário, sem grupo         | login; só as próprias diárias               |
| Autorizar                       | proponente (ORDENADOR(A) DE DESPESA)    | pode_autorizar_diarias + ser o proponente   |
| Revisão operacional (emite PCD) | FUNCIONARIO(A) CONTAS A PAGAR           | operador_contas_a_pagar                     |
| Agrupar em processo             | FUNCIONARIO(A) CONTAS A PAGAR           | pode_agrupar_verbas                         |
| Envio, lançamento, comprovante  | FUNCIONARIO(A) CONTAS A PAGAR           | operador_contas_a_pagar                     |
| Autorizar pagamento             | ORDENADOR(A) DE DESPESA                 | pode_autorizar_pagamento                    |
| Prestação (comprovar, encerrar) | beneficiário, sem grupo                 | ser o usuário do credor da diária           |
| Aceitar prestação               | FUNCIONARIO(A) CONTAS A PAGAR           | analisar_prestacao_contas                   |
| Importar, sincronizar SISCAC    | FUNCIONARIO(A) CONTAS A PAGAR           | pode_importar_diarias, pode_sincronizar_... |
| Cancelar, contingência, devolução | FUNCIONARIO(A) CONTAS A PAGAR         | operador_contas_a_pagar                     |
"""

import json
from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth.models import Group
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.urls import reverse

from apps.cadastros.models import CargosFuncoes
from apps.pagamentos.domain_models import EstadoProcesso
from apps.pagamentos.models import TiposDocumento
from apps.verbas_indenizatorias.constants import EstadoVerba
from apps.verbas_indenizatorias.models import (
    Diaria,
    PrestacaoContasDiaria,
    Tabela_Valores_Unitarios_Verbas_Indenizatorias,
    TiposDeVerbasIndenizatorias,
)
from tests.conftest import (
    mensagens,
    pdf_bytes,
    pdf_upload,
    status_de,
    submeter_formulario,
)
from tests.fabricas_verbas import dados_trechos, ida_e_volta, veiculo_proprio
from tests.integridade.rotas import rota_por_view

pytestmark = pytest.mark.django_db

def _ok(resposta, etapa):
    assert resposta.status_code < 400, f"Etapa '{etapa}' respondeu HTTP {resposta.status_code}"
    return resposta


def _estado(diaria):
    diaria.refresh_from_db()
    return diaria.estado


@pytest.fixture
def atores(personas, persona_factory, builder):
    """Um usuário por papel, todos pelos grupos canônicos. O beneficiário não tem grupo: só o vínculo
    com o credor da diária."""
    beneficiario = persona_factory("beneficiario")
    cargo = CargosFuncoes.objects.create(grupo="CONSELHEIROS", cargo_funcao="CONSELHEIRO EFETIVO")
    tipo, _ = TiposDeVerbasIndenizatorias.objects.get_or_create(tipo_de_verba_indenizatoria="DIÁRIA")
    Tabela_Valores_Unitarios_Verbas_Indenizatorias.objects.create(
        tipo=tipo, cargo_funcao=cargo, valor_unitario=Decimal("300.00")
    )
    credor = builder.credor(tipo="PF", nome="Conselheira Viajante", usuario=beneficiario.user, cargo_funcao=cargo)
    return {
        # Qualquer funcionário solicita diária (sem grupo); a autorização é do proponente.
        "solicitante": persona_factory("funcionario_de_outro_setor"),
        # O proponente é a presidência, no grupo do ordenador de despesa (pode_autorizar_diarias).
        "proponente": personas["ordenador"],
        "outro_proponente": persona_factory("outro_ordenador", grupos=["ORDENADOR(A) DE DESPESA"]),
        "operador": personas["operador"], "ordenador": personas["ordenador"], "contador": personas["contador"],
        "beneficiario": beneficiario, "credor": credor, "sem_permissao": personas["sem_permissao"],
    }


def _dados_diaria(credor, proponente, **extra):
    dados = {
        "data_solicitacao": "2026-05-02", "beneficiario": credor.pk, "proponente": proponente.pk,
        "tipo_solicitacao": "INICIAL", "data_saida": "2026-05-10", "data_retorno": "2026-05-12",
        "cidade_origem": "FLORIANOPOLIS", "cidade_destino": "CHAPECO", "objetivo": "Fiscalização regional",
        "meio_de_transporte": veiculo_proprio().pk, "quantidade_diarias": "2.5", "valor_total": "",
    }
    dados.update(extra)
    return dados


def _tipo_comprovante():
    """Comprovante semeado pelo headstart (antes, o beneficiário não tinha tipo de comprovante para escolher)."""
    return TiposDocumento.objects.get(
        ativo=True, tipo_documento="COMPROVANTE DE HOSPEDAGEM",
        tipo_pagamento__tipo_pagamento__iexact="VERBAS INDENIZATÓRIAS",
    )


def _pagar_processo(processo, operador, ordenador):
    """Esteira do processo de verbas até PAGO, pelas telas (envio, autorização, lançamento, comprovante)."""
    _ok(operador.post(reverse("pagamentos:enviar_para_autorizacao_action"),
                      {"processos_selecionados": [processo.pk]}), "envio para autorização")
    _ok(submeter_formulario(ordenador, reverse("pagamentos:painel_autorizacao"),
                            reverse("pagamentos:autorizar_pagamento_action"),
                            {"processos_selecionados": [processo.pk]}), "autorização do pagamento")
    assert status_de(processo) == EstadoProcesso.A_PAGAR_AUTORIZADO
    _ok(operador.post(reverse("pagamentos:marcar_como_lancado_action"), {"processo_id": processo.pk}), "lançamento")
    assert status_de(processo) == EstadoProcesso.LANCADO_AGUARDANDO_COMPROVANTE
    temp = default_storage.save("temp/temp_comprovante_diaria_e2e.pdf", ContentFile(pdf_bytes()))
    rota = rota_por_view("vincular_comprovantes_action")
    resposta = _ok(operador.post(rota.url_exemplo(), data=json.dumps({"processo_id": processo.pk, "comprovantes": [
        {"temp_path": temp, "valor_pago": str(processo.valor_liquido), "data_pagamento": "2026-05-08"}]}),
        content_type="application/json"), "comprovante de pagamento")
    assert json.loads(resposta.content)["sucesso"] is True, resposta.content
    assert status_de(processo) == EstadoProcesso.PAGO_EM_CONFERENCIA


@pytest.fixture
def autentique(monkeypatch):
    """Autentique simulada: guarda os signatários de cada documento enviado."""
    from apps.verbas_indenizatorias.views.solicitacoes import actions as revisao_actions

    enviados = []

    def _enviar(pdf_bytes, nome, signatarios):
        enviados.append((nome, signatarios))
        return {"id": f"doc-{len(enviados)}", "url": f"https://autentique.test/doc-{len(enviados)}"}

    monkeypatch.setattr(revisao_actions, "enviar_documento_para_assinatura", _enviar)
    return enviados


def test_tramitacao_completa_por_papel(atores, autentique):
    solicitante, proponente, operador = atores["solicitante"], atores["proponente"], atores["operador"]
    ordenador, beneficiario, credor = atores["ordenador"], atores["beneficiario"], atores["credor"]

    # 1. Cadastro por um funcionário de outro setor, sem grupo nem permissão.
    _ok(solicitante.get(reverse("verbas_indenizatorias:diaria_create")), "tela de cadastro")
    resposta = solicitante.post(reverse("verbas_indenizatorias:add_diaria_action"),
                               _dados_diaria(credor, proponente.user), follow=True)
    assert "Diária cadastrada com sucesso." in " ".join(mensagens(resposta)), mensagens(resposta)
    diaria = Diaria.objects.get(beneficiario=credor)
    assert diaria.estado == EstadoVerba.RASCUNHO
    assert diaria.criado_por_id == solicitante.user.pk
    assert diaria.valor_total == Decimal("750.00")  # 2,5 diárias × R$ 300,00

    # 1b. Pedido de reembolso de combustível junto com a diária (veículo próprio): os trechos de carro.
    url_pedido = reverse("verbas_indenizatorias:solicitar_reembolso_diaria_spoke", args=[diaria.pk])
    _ok(solicitante.get(url_pedido), "tela do pedido de reembolso")
    _ok(submeter_formulario(solicitante, url_pedido,
                            reverse("verbas_indenizatorias:solicitar_reembolso_diaria_action", args=[diaria.pk]),
                            dados_trechos(ida_e_volta(diaria))), "pedido de reembolso")
    reembolso = diaria.reembolsos_combustivel.get()
    assert reembolso.estado == EstadoVerba.RASCUNHO and reembolso.trechos.count() == 2
    assert not reembolso.calculo_informado  # km e preço ficam com o contas a pagar

    # 2. Solicitação de autorização.
    _ok(solicitante.post(reverse("verbas_indenizatorias:solicitar_autorizacao_diaria_action", args=[diaria.pk])),
        "solicitar autorização")
    assert _estado(diaria) == EstadoVerba.SOLICITADA
    reembolso.refresh_from_db()
    assert reembolso.estado == EstadoVerba.SOLICITADA  # segue junto com a diária

    # 3. Autorização: só o proponente indicado. O solicitante não autoriza (403) e outro membro da
    #    presidência, que autoriza diárias, não autoriza a dos outros.
    assert solicitante.post(
        reverse("verbas_indenizatorias:autorizar_diaria_action", args=[diaria.pk])
    ).status_code == 403
    atores["outro_proponente"].post(reverse("verbas_indenizatorias:autorizar_diaria_action", args=[diaria.pk]))
    assert _estado(diaria) == EstadoVerba.SOLICITADA
    painel = _ok(proponente.get(reverse("verbas_indenizatorias:painel_autorizacao_diarias")), "painel do proponente")
    assert f"#{diaria.pk}" in painel.content.decode() or str(diaria.pk) in painel.content.decode()
    _ok(submeter_formulario(proponente, reverse("verbas_indenizatorias:painel_autorizacao_diarias"),
                            reverse("verbas_indenizatorias:autorizar_diaria_action", args=[diaria.pk])), "autorização")
    assert _estado(diaria) == EstadoVerba.APROVADA
    diaria.refresh_from_db()
    assert diaria.autorizada is True
    reembolso.refresh_from_db()
    assert reembolso.estado == EstadoVerba.APROVADA  # a autorização do proponente vale para os dois

    # 4. Revisão operacional pelo operador de contas a pagar (emite o PCD).
    fila = _ok(operador.get(reverse("verbas_indenizatorias:revisar_solicitacoes_list")), "fila de revisão")
    assert any(item["id"] == diaria.pk for item in fila.context["solicitacoes"])
    resposta = _ok(submeter_formulario(
        operador,
        reverse("verbas_indenizatorias:revisar_solicitacao_verba_detail", args=["diaria", diaria.pk]),
        reverse("verbas_indenizatorias:aprovar_revisao_solicitacao_action", args=["diaria", diaria.pk]),
    ), "revisão")
    assert _estado(diaria) == EstadoVerba.REVISADA, (resposta.status_code, resposta.get("Location"))
    # O PCD vai para a assinatura do beneficiário (e-mail do usuário vinculado ao credor).
    assert len(autentique) == 1 and beneficiario.user.email in json.dumps(autentique[0][1])

    # 5. Agrupamento em processo de pagamento.
    agrupou = _ok(operador.post(reverse("verbas_indenizatorias:agrupar_verbas_detail", args=["diaria"]),
                                {"verbas_selecionadas": [diaria.pk]}), "agrupamento")
    # Quem agrupa cai no hub do processo de verbas recém-criado (antes: 403 para o contas a pagar).
    _ok(operador.get(agrupou["Location"]), "hub do processo de verbas após agrupar")
    diaria.refresh_from_db()
    processo = diaria.processo
    assert processo is not None and diaria.estado == EstadoVerba.ENVIADA_PAGAMENTO
    assert processo.valor_liquido == diaria.valor_total
    assert processo.credor_id == credor.pk

    # 6. Pagamento: operador e ordenador de despesa. A diária vira PAGA com o processo.
    _pagar_processo(processo, operador, ordenador)
    assert _estado(diaria) == EstadoVerba.PAGA

    # 7. Prestação de contas pelo próprio beneficiário.
    minhas = _ok(beneficiario.get(reverse("verbas_indenizatorias:minha_prestacao_list")), "minhas prestações")
    assert diaria in list(minhas.context["diarias"])
    url_prestacao = reverse("verbas_indenizatorias:prestacao_diaria_detail", args=[diaria.pk])
    tela = _ok(beneficiario.get(url_prestacao), "tela da prestação")
    tipo = _tipo_comprovante()
    assert tipo in tela.context["tipos_documento"]
    resposta = beneficiario.post(reverse("verbas_indenizatorias:registrar_comprovante_action", args=[diaria.pk]), {
        "comprovante-TOTAL_FORMS": "1", "comprovante-INITIAL_FORMS": "0",
        "comprovante-MIN_NUM_FORMS": "0", "comprovante-MAX_NUM_FORMS": "1000",
        "comprovante-0-tipo": str(tipo.pk), "comprovante-0-ordem": "1",
        "comprovante-0-arquivo": pdf_upload("hotel.pdf"),
    }, follow=True)
    _ok(resposta, "registrar comprovante")
    assert "Comprovantes atualizados com sucesso." in mensagens(resposta), mensagens(resposta)
    prestacao = PrestacaoContasDiaria.objects.get(diaria=diaria)
    assert prestacao.documentos.count() == 1
    resposta = beneficiario.post(reverse("verbas_indenizatorias:encerrar_prestacao_action", args=[diaria.pk]),
                                 follow=True)
    _ok(resposta, "encerrar prestação")
    prestacao.refresh_from_db()
    assert prestacao.estado == PrestacaoContasDiaria.ESTADO_ENCERRADA

    # 8. Aceite da prestação pelo operador: os comprovantes vão para o processo.
    docs_antes = processo.documentos.count()
    painel = _ok(operador.get(reverse("verbas_indenizatorias:revisar_prestacoes_list")), "fila de prestações")
    assert str(diaria.pk) in painel.content.decode()
    _ok(submeter_formulario(operador, reverse("verbas_indenizatorias:revisar_prestacao_detail", args=[prestacao.pk]),
                            reverse("verbas_indenizatorias:aceitar_prestacao_action", args=[prestacao.pk])), "aceite")
    prestacao.refresh_from_db()
    assert prestacao.estado == PrestacaoContasDiaria.ESTADO_ACEITA
    assert processo.documentos.count() > docs_antes


class TestQuemNaoTemOPapelEBarrado:
    """Cada etapa recusada para quem não tem o papel (status, não só a ausência de botão)."""

    @pytest.fixture
    def diaria(self, atores):
        from commons.workflow.carga import posicionar
        diaria = Diaria(
            beneficiario=atores["credor"], proponente=atores["proponente"].user, tipo_solicitacao="INICIAL",
            data_saida=date(2026, 6, 1), data_retorno=date(2026, 6, 2), cidade_origem="FLORIANOPOLIS",
            cidade_destino="LAGES", objetivo="Plenária", quantidade_diarias=Decimal("1.5"),
            meio_de_transporte=veiculo_proprio(), valor_total=Decimal("450.00"),
            criado_por=atores["solicitante"].user,
        )
        posicionar(diaria, EstadoVerba.RASCUNHO)
        return diaria

    def test_cadastro_aberto_a_qualquer_funcionario_logado(self, atores, client):
        for papel in ("solicitante", "beneficiario", "ordenador", "operador"):
            assert atores[papel].get(reverse("verbas_indenizatorias:diaria_create")).status_code == 200, papel
        assert client.get(reverse("verbas_indenizatorias:diaria_create")).status_code == 302  # login

    def test_solicitacao_assinada_continua_no_backoffice(self, atores):
        url = reverse("verbas_indenizatorias:diaria_assinada_create")
        assert atores["solicitante"].get(url).status_code == 403
        assert atores["operador"].get(url).status_code == 200

    def test_so_o_dono_ou_o_backoffice_solicita(self, atores, diaria, persona_factory):
        url = reverse("verbas_indenizatorias:solicitar_autorizacao_diaria_action", args=[diaria.pk])
        for intruso in (persona_factory("colega"), atores["ordenador"]):
            assert intruso.post(url).status_code == 403
        assert _estado(diaria) == EstadoVerba.RASCUNHO
        _ok(atores["solicitante"].post(url), "dono solicita")
        assert _estado(diaria) == EstadoVerba.SOLICITADA

    def test_funcionario_ve_so_as_proprias_diarias(self, atores, diaria, persona_factory):
        hub = reverse("verbas_indenizatorias:diaria_detail", args=[diaria.pk])
        assert persona_factory("colega").get(hub).status_code == 403
        for papel in ("solicitante", "beneficiario", "proponente", "operador"):
            assert atores[papel].get(hub).status_code == 200, papel
        lista = atores["solicitante"].get(reverse("verbas_indenizatorias:minhas_diarias_list"))
        assert diaria in lista.context["diarias"]
        assert diaria not in persona_factory("outro_colega").get(
            reverse("verbas_indenizatorias:minhas_diarias_list")).context["diarias"]
        assert atores["solicitante"].get(reverse("verbas_indenizatorias:diarias_list")).status_code == 403

    def test_pedido_de_reembolso_do_solicitante_so_em_rascunho(self, atores, diaria):
        from commons.workflow.carga import posicionar
        url = reverse("verbas_indenizatorias:solicitar_reembolso_diaria_action", args=[diaria.pk])
        hub = reverse("verbas_indenizatorias:diaria_detail", args=[diaria.pk])
        assert "Pedir reembolso de combustível" in atores["solicitante"].get(hub).content.decode()
        assert atores["beneficiario"].post(url, dados_trechos(ida_e_volta(diaria))).status_code == 302
        diaria.reembolsos_combustivel.get().delete()
        posicionar(diaria, EstadoVerba.SOLICITADA)
        assert atores["solicitante"].post(url, dados_trechos(ida_e_volta(diaria))).status_code == 403
        assert "Pedir reembolso de combustível" not in atores["solicitante"].get(hub).content.decode()
        assert "Pedir reembolso de combustível" in atores["operador"].get(hub).content.decode()

    def test_home_leva_funcionario_sem_papel_as_suas_diarias(self, persona_factory):
        resposta = persona_factory("recem_chegado").get(reverse("pagamentos:home_detail"))
        assert resposta.status_code == 302
        assert resposta.url == reverse("verbas_indenizatorias:minhas_diarias_list")

    def test_funcoes_de_backoffice_sao_negadas_ao_solicitante(self, atores, diaria):
        """Importação, sincronização SISCAC, demais verbas, cancelamento, contingência e devolução:
        contas a pagar. O setor solicitante só cadastra e solicita."""
        rotas = [
            ("get", "importar_diarias_detail", []), ("post", "importar_diarias_action", []),
            ("get", "sincronizar_diarias_list", []), ("post", "sincronizar_diarias_action", []),
            ("get", "reembolso_create", []), ("get", "jeton_create", []), ("get", "auxilio_create", []),
            ("get", "cancelar_diaria_spoke", [diaria.pk]), ("post", "cancelar_diaria_action", [diaria.pk]),
            ("get", "contingencias_diarias_list", []), ("get", "contingencia_diaria_create", [diaria.pk]),
            ("get", "devolucoes_diarias_list", []), ("get", "devolucao_diaria_create", [diaria.pk]),
        ]
        for metodo, nome, args in rotas:
            url = reverse(f"verbas_indenizatorias:{nome}", args=args)
            assert getattr(atores["solicitante"], metodo)(url).status_code == 403, nome
            assert getattr(atores["operador"], metodo)(url).status_code != 403, nome
        assert _estado(diaria) == EstadoVerba.RASCUNHO

    def test_hub_do_solicitante_nao_oferece_cancelar(self, atores, diaria):
        url = reverse("verbas_indenizatorias:diaria_detail", args=[diaria.pk])
        cancelar = reverse("verbas_indenizatorias:cancelar_diaria_spoke", args=[diaria.pk])
        assert cancelar not in atores["solicitante"].get(url).content.decode()
        assert cancelar in atores["operador"].get(url).content.decode()

    def test_autorizar_so_pelo_proponente(self, atores, diaria):
        from commons.workflow.carga import posicionar
        posicionar(diaria, EstadoVerba.SOLICITADA)
        outro = atores["outro_proponente"]
        resposta = outro.post(reverse("verbas_indenizatorias:autorizar_diaria_action", args=[diaria.pk]), follow=True)
        assert any("proponente" in m for m in mensagens(resposta))
        for papel in ("operador", "solicitante", "beneficiario"):
            r = atores[papel].post(reverse("verbas_indenizatorias:autorizar_diaria_action", args=[diaria.pk]))
            assert r.status_code == 403, papel
        assert _estado(diaria) == EstadoVerba.SOLICITADA

    def test_revisao_exige_contas_a_pagar(self, atores, diaria):
        from commons.workflow.carga import posicionar
        posicionar(diaria, EstadoVerba.APROVADA)
        for papel in ("solicitante", "beneficiario", "ordenador"):
            r = atores[papel].post(
                reverse("verbas_indenizatorias:aprovar_revisao_solicitacao_action", args=["diaria", diaria.pk])
            )
            assert r.status_code == 403, papel
        assert _estado(diaria) == EstadoVerba.APROVADA

    def test_agrupar_exige_pode_agrupar_verbas(self, atores, diaria):
        from commons.workflow.carga import posicionar
        posicionar(diaria, EstadoVerba.REVISADA)
        for papel in ("solicitante", "beneficiario", "ordenador"):
            r = atores[papel].post(reverse("verbas_indenizatorias:agrupar_verbas_detail", args=["diaria"]),
                                   {"verbas_selecionadas": [diaria.pk]})
            assert r.status_code == 403, papel
        diaria.refresh_from_db()
        assert diaria.processo_id is None

    def test_prestacao_de_outro_beneficiario_e_negada(self, atores, diaria, persona_factory, builder):
        intruso = persona_factory("outro_benef")
        builder.credor(tipo="PF", usuario=intruso.user)
        url = reverse("verbas_indenizatorias:prestacao_diaria_detail", args=[diaria.pk])
        assert intruso.get(url).status_code == 403
        assert intruso.post(reverse("verbas_indenizatorias:encerrar_prestacao_action", args=[diaria.pk])).status_code == 403
        assert atores["beneficiario"].get(url).status_code == 200

    def test_aceite_exige_analise_de_prestacao(self, atores, diaria):
        from apps.verbas_indenizatorias.services.prestacao import (
            obter_ou_criar_prestacao,
        )
        prestacao = obter_ou_criar_prestacao(diaria)
        for papel in ("beneficiario", "solicitante", "ordenador"):
            r = atores[papel].post(reverse("verbas_indenizatorias:aceitar_prestacao_action", args=[prestacao.pk]))
            assert r.status_code == 403, papel


class TestDiariaSemValor:
    def test_revisao_recusa_diaria_sem_valor_sem_emitir_pcd(self, atores, autentique, builder):
        from commons.workflow.carga import posicionar
        sem_cargo = builder.credor(tipo="PF")
        diaria = Diaria(
            beneficiario=sem_cargo, proponente=atores["proponente"].user, tipo_solicitacao="INICIAL",
            data_saida=date(2026, 7, 1), data_retorno=date(2026, 7, 2), cidade_origem="FLORIANOPOLIS",
            cidade_destino="LAGES", objetivo="Plenária", quantidade_diarias=Decimal("1.5"),
        )
        posicionar(diaria, EstadoVerba.APROVADA)
        assert diaria.valor_total is None
        resposta = atores["operador"].post(
            reverse("verbas_indenizatorias:aprovar_revisao_solicitacao_action", args=["diaria", diaria.pk]), follow=True
        )
        assert any("sem valor" in m for m in mensagens(resposta)), mensagens(resposta)
        assert _estado(diaria) == EstadoVerba.APROVADA
        assert autentique == []
        assert not diaria.assinaturas_autentique.exists()

    def test_cadastro_avisa_que_a_diaria_ficou_sem_valor(self, atores, builder):
        sem_cargo = builder.credor(tipo="PF")
        resposta = atores["solicitante"].post(reverse("verbas_indenizatorias:add_diaria_action"),
                                             _dados_diaria(sem_cargo, atores["proponente"].user), follow=True)
        assert any("ficou sem valor" in m for m in mensagens(resposta)), mensagens(resposta)

    def test_erro_no_cadastro_mantem_os_dados(self, atores):
        resposta = atores["solicitante"].post(
            reverse("verbas_indenizatorias:add_diaria_action"),
            _dados_diaria(atores["credor"], atores["proponente"].user, data_retorno="2026-05-01"),
        )
        assert resposta.status_code == 400
        assert 'value="CHAPECO"' in resposta.content.decode()
        assert resposta.context["form"].errors


class TestGruposCanonicosCobremOFluxo:
    """Quais etapas os grupos do ``setup_headstart`` permitem sem permissão avulsa."""

    @staticmethod
    def _perms_do_grupo(nome):
        grupo = Group.objects.get(name=nome)
        return {f"{p.content_type.app_label}.{p.codename}" for p in grupo.permissions.select_related("content_type")}

    def test_contas_a_pagar_revisa_e_aceita_prestacao(self, headstart):
        perms = self._perms_do_grupo("FUNCIONARIO(A) CONTAS A PAGAR")
        assert "pagamentos.operador_contas_a_pagar" in perms
        assert "verbas_indenizatorias.analisar_prestacao_contas" in perms

    def test_ordenador_autoriza_o_pagamento(self, headstart):
        assert "pagamentos.pode_autorizar_pagamento" in self._perms_do_grupo("ORDENADOR(A) DE DESPESA")

    def test_nao_ha_grupo_de_solicitante(self, headstart):
        """Qualquer funcionário solicita: cadastrar diária não depende de grupo."""
        assert not Group.objects.filter(name__icontains="SOLICITANTE").exists()

    def test_importacao_sincronizacao_e_demais_verbas_sao_do_contas_a_pagar(self, headstart):
        backoffice = {
            "verbas_indenizatorias.pode_importar_diarias", "verbas_indenizatorias.pode_sincronizar_diarias_siscac",
            "verbas_indenizatorias.pode_gerenciar_reembolsos", "verbas_indenizatorias.pode_gerenciar_jetons",
            "verbas_indenizatorias.pode_gerenciar_auxilios", "verbas_indenizatorias.pode_gerenciar_diarias",
        }
        for grupo in ("FUNCIONARIO(A) CONTAS A PAGAR", "SUPERVISOR(A) CONTAS A PAGAR"):
            assert backoffice <= self._perms_do_grupo(grupo)
        donos = {
            g.name for g in Group.objects.filter(
                permissions__codename__in=["pode_importar_diarias", "pode_sincronizar_diarias_siscac"]
            )
        }
        assert donos == {"FUNCIONARIO(A) CONTAS A PAGAR", "SUPERVISOR(A) CONTAS A PAGAR"}

    def test_contas_a_pagar_agrupa(self, headstart):
        for grupo in ("FUNCIONARIO(A) CONTAS A PAGAR", "SUPERVISOR(A) CONTAS A PAGAR"):
            assert "verbas_indenizatorias.pode_agrupar_verbas" in self._perms_do_grupo(grupo)
            assert "verbas_indenizatorias.pode_gerenciar_processos_verbas" in self._perms_do_grupo(grupo)

    def test_proponente_e_quem_autoriza_diarias(self, headstart, personas, persona_factory):
        from apps.verbas_indenizatorias.forms import DiariaForm
        opcoes = set(DiariaForm().fields["proponente"].queryset)
        assert personas["ordenador"].user in opcoes and personas["admin"].user in opcoes
        assert personas["operador"].user not in opcoes

    def test_beneficiario_sem_grupo_presta_contas_da_propria_diaria(self, persona_factory, builder):
        from commons.workflow.carga import posicionar
        usuario = persona_factory("so_beneficiario")
        credor = builder.credor(tipo="PF", usuario=usuario.user)
        diaria = Diaria(
            beneficiario=credor, tipo_solicitacao="INICIAL", data_saida=date(2026, 8, 1),
            data_retorno=date(2026, 8, 2), cidade_origem="FLORIANOPOLIS", cidade_destino="LAGES",
            objetivo="Plenária", quantidade_diarias=Decimal("1.5"), valor_total=Decimal("450.00"),
        )
        posicionar(diaria, EstadoVerba.PAGA)
        assert usuario.get(reverse("verbas_indenizatorias:minha_prestacao_list")).status_code == 200
        assert usuario.get(reverse("verbas_indenizatorias:prestacao_diaria_detail", args=[diaria.pk])).status_code == 200
        termo = usuario.get(reverse("verbas_indenizatorias:termo_prestacao_contas_pdf", args=[diaria.pk]))
        assert termo.status_code == 200
        # Sem grupo, nenhuma lista de verbas de outros.
        assert usuario.get(reverse("verbas_indenizatorias:diarias_list")).status_code == 403
