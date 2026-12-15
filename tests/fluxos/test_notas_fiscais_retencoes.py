"""Registro de notas fiscais e retenções na tela fiscal do processo — docs/fluxos/retencoes.md §1.

É a origem de toda retenção do módulo: o usuário marca um documento do processo como nota fiscal,
preenche os dados e as retenções, e cada retenção nasce "A RETER" com a competência calculada pela
regra do código. Antes da correção do BUG-052 as duas ações da tela não tinham rota (a tela dava 500)
e, mesmo roteadas, falhavam para documentos que não fossem boleto.
"""

import json
from datetime import date
from decimal import Decimal

import pytest
from django.contrib.contenttypes.models import ContentType
from django.urls import reverse

from apps.pagamentos.domain_models import (
    Boleto_Bancario,
    DocumentoProcesso,
    EstadoProcesso,
)
from apps.retencoes.models import CodigosImposto, DocumentoFiscal, RetencaoImposto
from commons.workflow.carga import posicionar

pytestmark = pytest.mark.django_db

PERM_EDITAR = "pagamentos.pode_editar_processos_pagamento"
PENDENCIA_ATESTE = "ATESTE DE LIQUIDAÇÃO"


@pytest.fixture
def editor(persona_factory):
    """Funcionário(a) de contas a pagar com o grupo canônico, como em produção (BUG-011)."""
    return persona_factory("editor_fiscal", grupos=["FUNCIONARIO(A) CONTAS A PAGAR"])


@pytest.fixture
def processo(builder):
    return builder.criar(EstadoProcesso.A_EMPENHAR, valor=Decimal("1000.00"))


@pytest.fixture
def documento(builder, processo):
    return builder.anexar(processo, "NOTA FISCAL (NF)")


@pytest.fixture
def codigo_emissao():
    codigo, _ = CodigosImposto.objects.get_or_create(
        codigo="1708", defaults={"aliquota": Decimal("1.50"), "regra_competencia": "emissao"}
    )
    codigo.regra_competencia = "emissao"
    codigo.save()
    return codigo


def _toggle(persona, processo, documento):
    url = reverse(
        "pagamentos:toggle_documento_fiscal_action",
        kwargs={"processo_pk": processo.pk, "documento_pk": documento.pk},
    )
    return persona.post(url)


def _salvar(persona, processo, nota, payload):
    url = reverse(
        "pagamentos:salvar_nota_fiscal_action", kwargs={"processo_pk": processo.pk, "nota_pk": nota.pk}
    )
    return persona.post(url, data=json.dumps(payload), content_type="application/json")


def _nota_marcada(editor, processo, documento):
    resp = _toggle(editor, processo, documento)
    assert resp.status_code == 200, resp.content
    return DocumentoFiscal.objects.get(pk=resp.json()["nota_id"])


def _payload(builder, *, codigo=None, retencoes=(), **campos):
    emitente = campos.pop("emitente", None) or builder.credor()
    dados = {
        "nome_emitente": str(emitente.pk),
        "serie_nota_fiscal": "A1",
        "numero_nota_fiscal": "123",
        "data_emissao": "2026-02-10",
        "valor_bruto": "1000.00",
        "fiscal_contrato": None,
        "codigo_servico_inss": "100000001",
        "is_rendimento_isento": False,
        "tpIsencao": None,
        "descIsencao": None,
        "atestada": True,
        "imposto_codes": [str(codigo.pk) for _ in retencoes] if codigo else [],
        "imposto_rendimentos": ["1000.00" for _ in retencoes],
        "imposto_values": [str(valor) for valor in retencoes],
        "imposto_beneficiarios": [str(emitente.pk) for _ in retencoes],
    }
    dados.update(campos)
    return dados


def _tem_pendencia_ateste(processo):
    """Pendência de ateste em aberto (a pendência resolvida fica na trilha, não é apagada)."""
    return processo.pendencias.filter(tipo__tipo_pendencia=PENDENCIA_ATESTE, estado="a_resolver").exists()


# --------------------------------------------------------------------------- tela


def test_tela_fiscal_abre_e_lista_a_nota_vinculada(editor, processo, documento):
    nota = _nota_marcada(editor, processo, documento)

    resp = editor.get(reverse("pagamentos:processo_fiscais_detail", kwargs={"pk": processo.pk}))

    assert resp.status_code == 200
    conteudo = resp.content.decode()
    assert reverse(
        "pagamentos:salvar_nota_fiscal_action", kwargs={"processo_pk": processo.pk, "nota_pk": nota.pk}
    ) in conteudo
    assert f'data-nota-id="{nota.pk}"' in conteudo


def test_sem_permissao_de_edicao_nao_altera_notas(persona_factory, processo, documento):
    leitor = persona_factory("leitor", perms=["pagamentos.pode_visualizar_processos_pagamento"])

    assert _toggle(leitor, processo, documento).status_code == 403
    assert not DocumentoFiscal.objects.filter(processo=processo).exists()


# --------------------------------------------------------------------------- alternar documento


def test_marcar_documento_comum_como_nota_fiscal(editor, processo, documento):
    nota = _nota_marcada(editor, processo, documento)

    assert nota.processo == processo
    assert nota.object_id == documento.pk
    assert nota.content_type == ContentType.objects.get_for_model(DocumentoProcesso)


def test_marcar_boleto_como_nota_fiscal(editor, builder, processo):
    base = builder.anexar(processo, "BOLETO BANCÁRIO")
    boleto = Boleto_Bancario(documentoprocesso_ptr=base, codigo_barras="1" * 47)
    boleto.save_base(raw=True)

    nota = _nota_marcada(editor, processo, base)
    assert nota.object_id == base.pk

    # Desmarcar encontra a nota pelo mesmo documento.
    assert _toggle(editor, processo, base).json()["status"] == "removed"
    assert not DocumentoFiscal.objects.filter(pk=nota.pk).exists()


def test_desmarcar_reconhece_nota_legada_vinculada_ao_boleto(editor, builder, processo, documento):
    """Notas antigas foram vinculadas com o ContentType de BoletoBancario."""
    nota = DocumentoFiscal.objects.create(
        processo=processo, content_type=ContentType.objects.get_for_model(Boleto_Bancario),
        object_id=documento.pk, numero_nota_fiscal="LEG-1", data_emissao=date(2026, 1, 2),
        valor_bruto=Decimal(10), valor_liquido=Decimal(10),
    )

    assert _toggle(editor, processo, documento).json()["status"] == "removed"
    assert not DocumentoFiscal.objects.filter(pk=nota.pk).exists()


def test_documento_de_outro_processo_da_404(editor, builder, processo):
    outro = builder.anexar(builder.criar(), "NOTA FISCAL (NF)")
    assert _toggle(editor, processo, outro).status_code == 404


def test_desmarcar_remove_nota_retencoes_e_recalcula_totais(editor, builder, processo, documento, codigo_emissao):
    nota = _nota_marcada(editor, processo, documento)
    assert _salvar(editor, processo, nota, _payload(builder, codigo=codigo_emissao, retencoes=["15.00"])).status_code == 200

    resp = _toggle(editor, processo, documento)

    assert resp.json()["status"] == "removed"
    assert not RetencaoImposto.objects.filter(nota_fiscal_id=nota.pk).exists()
    processo.refresh_from_db()
    assert processo.valor_bruto == 0 and processo.valor_liquido == 0


def test_nao_desmarca_nota_com_retencao_ja_agrupada(editor, builder, processo, documento, codigo_emissao):
    nota = _nota_marcada(editor, processo, documento)
    _salvar(editor, processo, nota, _payload(builder, codigo=codigo_emissao, retencoes=["15.00"]))
    recolhimento = builder.criar(EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO)
    nota.retencoes.update(processo_pagamento=recolhimento)

    resp = _toggle(editor, processo, documento)

    assert resp.status_code == 409
    assert "agrupadas" in resp.json()["message"]
    assert DocumentoFiscal.objects.filter(pk=nota.pk).exists()
    assert nota.retencoes.count() == 1


def test_gestao_fiscal_bloqueada_no_pos_pagamento(editor, builder, documento, processo):
    nota = _nota_marcada(editor, processo, documento)
    posicionar(processo, EstadoProcesso.PAGO_EM_CONFERENCIA)

    assert _toggle(editor, processo, documento).status_code == 409
    assert _salvar(editor, processo, nota, _payload(builder)).status_code == 409
    assert DocumentoFiscal.objects.filter(pk=nota.pk).exists()


# --------------------------------------------------------------------------- salvar nota


def test_salvar_nota_grava_dados_retencoes_e_totais(editor, builder, processo, documento, codigo_emissao):
    nota = _nota_marcada(editor, processo, documento)
    beneficiario = builder.credor()
    emitente = builder.credor()
    payload = _payload(builder, codigo=codigo_emissao, retencoes=["15.00", "30.00"], emitente=emitente)
    payload["imposto_beneficiarios"] = [str(beneficiario.pk), ""]

    resp = _salvar(editor, processo, nota, payload)

    assert resp.status_code == 200, resp.content
    assert resp.json()["status"] == "ok"
    nota.refresh_from_db()
    assert nota.nome_emitente == emitente
    assert nota.cnpj_emitente == emitente.cpf_cnpj
    assert (nota.serie_nota_fiscal, nota.numero_nota_fiscal) == ("A1", "123")
    assert nota.data_emissao == date(2026, 2, 10)
    assert nota.codigo_servico_inss == "100000001"
    assert nota.valor_bruto == Decimal("1000.00")
    assert nota.valor_liquido == Decimal("955.00")

    retencoes = list(nota.retencoes.order_by("id"))
    assert [r.valor for r in retencoes] == [Decimal("15.00"), Decimal("30.00")]
    assert all(r.rotulo_estado == "A RETER" for r in retencoes)
    assert all(r.competencia == date(2026, 2, 1) for r in retencoes)  # regra "emissao"
    assert retencoes[0].beneficiario == beneficiario and retencoes[1].beneficiario is None

    processo.refresh_from_db()
    assert (processo.valor_bruto, processo.valor_liquido) == (Decimal("1000.00"), Decimal("955.00"))


def test_salvar_novamente_preserva_campos_e_ids(editor, builder, processo, documento, codigo_emissao):
    nota = _nota_marcada(editor, processo, documento)
    payload = _payload(builder, codigo=codigo_emissao, retencoes=["15.00"])
    _salvar(editor, processo, nota, payload)
    retencao_id = nota.retencoes.get().pk

    payload.update({"data_emissao": "2026-03-05", "imposto_values": ["20.00"]})
    assert _salvar(editor, processo, nota, payload).status_code == 200

    nota.refresh_from_db()
    assert nota.serie_nota_fiscal == "A1" and nota.codigo_servico_inss == "100000001"
    retencao = nota.retencoes.get()
    assert retencao.pk == retencao_id
    assert retencao.valor == Decimal("20.00")
    assert retencao.competencia == date(2026, 3, 1)  # competência recalculada com a nova emissão
    assert nota.valor_liquido == Decimal("980.00")


def test_mudar_so_a_emissao_recalcula_competencia(editor, builder, processo, documento, codigo_emissao):
    nota = _nota_marcada(editor, processo, documento)
    payload = _payload(builder, codigo=codigo_emissao, retencoes=["15.00"])
    _salvar(editor, processo, nota, payload)

    payload["data_emissao"] = "2026-04-20"
    _salvar(editor, processo, nota, payload)

    assert nota.retencoes.get().competencia == date(2026, 4, 1)


def test_remover_linha_de_retencao(editor, builder, processo, documento, codigo_emissao):
    nota = _nota_marcada(editor, processo, documento)
    payload = _payload(builder, codigo=codigo_emissao, retencoes=["15.00", "30.00"])
    _salvar(editor, processo, nota, payload)

    payload = _payload(builder, codigo=codigo_emissao, retencoes=["15.00"])
    assert _salvar(editor, processo, nota, payload).status_code == 200

    assert nota.retencoes.count() == 1
    nota.refresh_from_db()
    assert nota.valor_liquido == Decimal("985.00")


def test_linhas_em_branco_sao_ignoradas(editor, builder, processo, documento, codigo_emissao):
    nota = _nota_marcada(editor, processo, documento)
    payload = _payload(builder, codigo=codigo_emissao, retencoes=["15.00"])
    payload["imposto_codes"].append("")
    payload["imposto_values"].append("")

    assert _salvar(editor, processo, nota, payload).status_code == 200
    assert nota.retencoes.count() == 1


def test_rendimento_isento_e_persistido(editor, builder, processo, documento):
    nota = _nota_marcada(editor, processo, documento)
    payload = _payload(builder, is_rendimento_isento=True, tpIsencao="01", descIsencao="Entidade imune")

    assert _salvar(editor, processo, nota, payload).status_code == 200

    nota.refresh_from_db()
    assert nota.is_rendimento_isento and nota.tpIsencao == "01" and nota.descIsencao == "Entidade imune"

    payload["is_rendimento_isento"] = False
    _salvar(editor, processo, nota, payload)
    nota.refresh_from_db()
    assert not nota.is_rendimento_isento and nota.tpIsencao is None and nota.descIsencao is None


def test_fiscal_do_contrato_e_registrado_na_liquidacao(editor, builder, processo, documento, persona_factory):
    fiscal = persona_factory("fiscal_contrato").user
    nota = _nota_marcada(editor, processo, documento)

    assert _salvar(editor, processo, nota, _payload(builder, fiscal_contrato=str(fiscal.pk))).status_code == 200

    nota.refresh_from_db()
    assert nota.liquidacao.fiscal_contrato == fiscal


def test_pendencia_de_ateste_acompanha_a_nota(editor, builder, processo, documento):
    nota = _nota_marcada(editor, processo, documento)

    _salvar(editor, processo, nota, _payload(builder, atestada=False))
    assert _tem_pendencia_ateste(processo)

    _salvar(editor, processo, nota, _payload(builder, atestada=True))
    assert not _tem_pendencia_ateste(processo)


ENTRADAS_INVALIDAS = {
    "numero vazio": {"numero_nota_fiscal": ""},
    "data invalida": {"data_emissao": "10/02/2026"},
    "valor bruto zero": {"valor_bruto": "0"},
    "valor bruto texto": {"valor_bruto": "abc"},
    "emitente inexistente": {"nome_emitente": "999999"},
    "fiscal inexistente": {"fiscal_contrato": "999999"},
    "codigo inexistente": {"imposto_codes": ["999999"]},
    "beneficiario inexistente": {"imposto_beneficiarios": ["999999"]},
    "retencao negativa": {"imposto_values": ["-1.00"]},
    "retencao sem valor": {"imposto_values": [""]},
    "retencao maior que bruto": {"imposto_values": ["1000.01"]},
    "isento sem tipo": {"is_rendimento_isento": True, "tpIsencao": None},
    "lista malformada": {"imposto_values": "15.00"},
}


@pytest.mark.parametrize("alteracao", ENTRADAS_INVALIDAS.values(), ids=ENTRADAS_INVALIDAS.keys())
def test_entrada_invalida_retorna_400_sem_alterar_nada(editor, builder, processo, documento, codigo_emissao, alteracao):
    nota = _nota_marcada(editor, processo, documento)
    numero_original = nota.numero_nota_fiscal
    payload = _payload(builder, codigo=codigo_emissao, retencoes=["15.00"])
    payload.update(alteracao)

    resp = _salvar(editor, processo, nota, payload)

    assert resp.status_code == 400, resp.content
    assert resp.json()["message"]  # o frontend exibe "message"
    nota.refresh_from_db()
    assert nota.numero_nota_fiscal == numero_original
    assert nota.nome_emitente is None
    assert not nota.retencoes.exists()


def test_json_invalido_retorna_400(editor, processo, documento):
    nota = _nota_marcada(editor, processo, documento)
    url = reverse("pagamentos:salvar_nota_fiscal_action", kwargs={"processo_pk": processo.pk, "nota_pk": nota.pk})

    resp = editor.post(url, data="{", content_type="application/json")

    assert resp.status_code == 400 and resp.json()["message"] == "JSON inválido."


def test_retencao_agrupada_nao_pode_ser_alterada_nem_removida(editor, builder, processo, documento, codigo_emissao):
    nota = _nota_marcada(editor, processo, documento)
    payload = _payload(builder, codigo=codigo_emissao, retencoes=["15.00", "30.00"])
    _salvar(editor, processo, nota, payload)
    agrupada = nota.retencoes.order_by("id").first()
    agrupada.processo_pagamento = builder.criar(EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO)
    agrupada.save(update_fields=["processo_pagamento"])

    alterada = dict(payload, imposto_values=["99.00", "30.00"])
    assert _salvar(editor, processo, nota, alterada).status_code == 409

    removida = _payload(builder, codigo=codigo_emissao, retencoes=[])
    assert _salvar(editor, processo, nota, removida).status_code == 409

    agrupada.refresh_from_db()
    assert agrupada.valor == Decimal("15.00")
    assert nota.retencoes.count() == 2

    # Mexer apenas na retenção ainda não agrupada continua permitido.
    so_a_livre = dict(payload, imposto_values=["15.00", "35.00"])
    assert _salvar(editor, processo, nota, so_a_livre).status_code == 200
    assert sorted(nota.retencoes.values_list("valor", flat=True)) == [Decimal("15.00"), Decimal("35.00")]


# --------------------------------------------------------------------------- ponta a ponta


def test_retencao_registrada_na_tela_chega_ao_painel_e_e_agrupada(editor, builder, processo, documento,
                                                                   codigo_emissao, persona_factory):
    nota = _nota_marcada(editor, processo, documento)
    assert _salvar(editor, processo, nota, _payload(builder, codigo=codigo_emissao, retencoes=["15.00"])).status_code == 200
    retencao = nota.retencoes.get()

    operador = persona_factory("ret", grupos=["OPERADOR(A) DE RETENÇÕES"])
    painel = operador.get(reverse("retencoes:impostos_list"))
    assert painel.status_code == 200

    resp = operador.post(reverse("retencoes:agrupar_retencoes_action"),
                         {"retencao_ids": [retencao.pk], "confirmar_avisos": "1"})

    assert resp.status_code == 302
    retencao.refresh_from_db()
    assert retencao.processo_pagamento is not None
    assert retencao.processo_pagamento.valor_bruto == Decimal("15.00")
