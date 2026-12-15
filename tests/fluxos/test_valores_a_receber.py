"""Valores a receber: fluxo único para dinheiro que volta ao conselho (workflows/valor_a_receber.yaml).

Cobre as duas naturezas (acerto regular e irregularidade), o contraditório opcional, recebimentos
parciais e suas formas, a segregação do devedor, o ajuste por contingência e a geração automática
pelos fluxos de origem (cancelamento pago, encargos de atraso das retenções).
"""

from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.urls import reverse
from django.utils import timezone

from apps.pagamentos.domain_models import DevolucaoProcessual, EstadoProcesso
from apps.valores_receber import services
from apps.valores_receber.models import ValorAReceber
from tests.conftest import pdf_upload

pytestmark = pytest.mark.django_db

HOJE = timezone.localdate()


@pytest.fixture
def operador(personas):
    return personas["operador"]


@pytest.fixture
def ordenador(personas):
    return personas["ordenador"]


@pytest.fixture
def processo_pago(builder):
    return builder.em_status(EstadoProcesso.PAGO_EM_CONFERENCIA)


def _irregularidade(processo, usuario, valor="300.00", devedor="credor"):
    return services.criar_valor_a_receber(
        processo=processo, motivo=ValorAReceber.MOTIVO_PAGAMENTO_A_MAIOR, valor=Decimal(valor),
        descricao="Boleto pago em duplicidade.", usuario=usuario,
        devedor=processo.credor if devedor == "credor" else devedor,
    )


def _receber(operador, valor_a_receber, valor, **extra):
    dados = {"valor": valor, "data": HOJE.isoformat(), "forma": "deposito", "comprovante": pdf_upload("gru.pdf")}
    dados.update(extra)
    return operador.post(reverse("valores_receber:recebimento_action", args=[valor_a_receber.pk]), dados)


def _estado(obj):
    obj.refresh_from_db()
    return obj.estado


# ---------------------------------------------------------------------------------------------------
# Irregularidade com contraditório completo, pelas telas
# ---------------------------------------------------------------------------------------------------
@pytest.mark.fluxo_feliz
def test_irregularidade_notificacao_defesa_decisao_e_recebimento_parcelado(operador, ordenador, processo_pago):
    assert operador.get(reverse("valores_receber:novo") + f"?processo={processo_pago.pk}").status_code == 200
    resposta = operador.post(reverse("valores_receber:novo"), {
        "processo_origem": processo_pago.pk, "motivo": "pagamento_a_maior", "natureza": "irregularidade",
        "tipo_devedor": "credor", "devedor": processo_pago.credor_id, "valor": "300.00",
        "descricao": "Boleto pago em duplicidade.",
    })
    valor = ValorAReceber.objects.get()
    assert resposta.url == reverse("valores_receber:detalhe", args=[valor.pk])
    assert valor.estado == "apurado" and not valor.gerado_automaticamente

    # Em apuração não se recebe: a cobrança ainda não foi liberada.
    _receber(operador, valor, "100.00")
    assert not valor.recebimentos.exists()

    operador.post(reverse("valores_receber:notificar_action", args=[valor.pk]), {
        "notificacao": pdf_upload("notificacao.pdf"), "notificado_em": HOJE.isoformat(),
        "prazo_defesa": (HOJE + timedelta(days=10)).isoformat(),
    })
    assert _estado(valor) == "notificado"

    # Com o prazo correndo e sem defesa, o ordenador ainda não decide.
    ordenador.post(reverse("valores_receber:decidir_action", args=[valor.pk]),
                   {"decisao": "rejeitar", "fundamentacao": "Sem defesa."})
    assert _estado(valor) == "notificado"

    operador.post(reverse("valores_receber:defesa_action", args=[valor.pk]),
                  {"defesa": pdf_upload("defesa.pdf"), "recebida_em": HOJE.isoformat()})
    assert _estado(valor) == "em_decisao"

    # O operador não decide a defesa; o ordenador sim.
    assert operador.post(reverse("valores_receber:decidir_action", args=[valor.pk]),
                         {"decisao": "rejeitar", "fundamentacao": "x"}).status_code == 403
    ordenador.post(reverse("valores_receber:decidir_action", args=[valor.pk]),
                   {"decisao": "rejeitar", "fundamentacao": "Duplicidade comprovada pelo extrato."})
    assert _estado(valor) == "a_receber"
    assert valor.decidido_por == ordenador.user

    _receber(operador, valor, "100.00")
    assert _estado(valor) == "a_receber" and valor.saldo_a_receber == Decimal("200.00")
    _receber(operador, valor, "250.00")  # passa do saldo: recusado
    assert valor.recebimentos.count() == 1
    _receber(operador, valor, "200.00")
    assert _estado(valor) == "recebido"
    assert DevolucaoProcessual.objects.filter(processo=processo_pago).count() == 2
    processo_pago.refresh_from_db()
    assert processo_pago.valor_efetivo == processo_pago.valor_liquido - Decimal("300.00")

    pagina = operador.get(reverse("valores_receber:detalhe", args=[valor.pk])).content.decode()
    assert "RECEBIDO" in pagina and "Duplicidade comprovada" in pagina
    lista = operador.get(reverse("valores_receber:lista")).content.decode()
    assert reverse("valores_receber:detalhe", args=[valor.pk]) in lista


def test_defesa_acolhida_cancela_o_valor(operador, ordenador, processo_pago):
    valor = _irregularidade(processo_pago, operador.user)
    services.notificar(valor, notificacao=pdf_upload("n.pdf"), notificado_em=HOJE,
                       prazo_defesa=HOJE + timedelta(days=5), usuario=operador.user)
    services.registrar_defesa(valor, defesa=pdf_upload("d.pdf"), recebida_em=HOJE, usuario=operador.user)
    services.decidir_defesa(valor, acolher=True, fundamentacao="Pagamento era devido.", usuario=ordenador.user)
    assert _estado(valor) == "cancelado"


def test_prazo_vencido_sem_defesa_libera_a_cobranca(operador, ordenador, processo_pago):
    valor = _irregularidade(processo_pago, operador.user)
    services.notificar(valor, notificacao=pdf_upload("n.pdf"), notificado_em=HOJE - timedelta(days=20),
                       prazo_defesa=HOJE - timedelta(days=5), usuario=operador.user)
    services.decidir_defesa(valor, acolher=False, fundamentacao="Prazo vencido sem manifestação.",
                            usuario=ordenador.user)
    assert _estado(valor) == "a_receber"


def test_notificar_exige_devedor_e_notificacao(operador, processo_pago):
    valor = services.criar_valor_a_receber(
        processo=processo_pago, motivo=ValorAReceber.MOTIVO_MULTA_JUROS_ATRASO, valor=Decimal("12.00"),
        descricao="Multa da guia.", usuario=operador.user, tipo_devedor=ValorAReceber.DEVEDOR_SERVIDOR,
    )
    with pytest.raises(ValidationError, match="Identifique o devedor"):
        services.notificar(valor, notificacao=pdf_upload("n.pdf"), notificado_em=HOJE,
                           prazo_defesa=HOJE + timedelta(days=5), usuario=operador.user)
    assert _estado(valor) == "apurado"


# ---------------------------------------------------------------------------------------------------
# Contraditório opcional (decisão consciente) e configurável
# ---------------------------------------------------------------------------------------------------
def test_cobrar_sem_contraditorio_com_justificativa_e_ciencia(operador, processo_pago):
    valor = _irregularidade(processo_pago, operador.user)
    url = reverse("valores_receber:dispensar_contraditorio_action", args=[valor.pk])
    operador.post(url, {"justificativa": "Credor já reconheceu por e-mail e vai devolver."})  # sem ciência
    assert _estado(valor) == "apurado"
    operador.post(url, {"justificativa": "Credor já reconheceu por e-mail e vai devolver.", "ciente": "on"})
    assert _estado(valor) == "a_receber"
    from commons.workflow.models import TransicaoRegistro

    registro = TransicaoRegistro.do_objeto(valor).get(transicao="dispensar_contraditorio")
    assert "reconheceu" in registro.justificativa and registro.usuario == operador.user
    from commons.workflow.models import AvisoReconhecido

    assert AvisoReconhecido.do_objeto(processo_pago).filter(codigo="contraditorio_dispensado").exists()


def test_instalacao_pode_tornar_o_contraditorio_obrigatorio(operador, processo_pago, settings):
    settings.VALORES_RECEBER_CONTRADITORIO_OBRIGATORIO = True
    valor = _irregularidade(processo_pago, operador.user)
    with pytest.raises(ValidationError, match="contraditório é obrigatório"):
        services.dispensar_contraditorio(valor, justificativa="x", ciente=True, usuario=operador.user)
    assert "form-dispensar" not in operador.get(reverse("valores_receber:detalhe", args=[valor.pk])).content.decode()


# ---------------------------------------------------------------------------------------------------
# Acerto regular e formas de recebimento
# ---------------------------------------------------------------------------------------------------
def test_acerto_regular_nasce_a_receber(operador, processo_pago):
    valor = services.criar_valor_a_receber(
        processo=processo_pago, motivo=ValorAReceber.MOTIVO_DIARIA_NAO_UTILIZADA, valor=Decimal("150.00"),
        descricao="Viagem encurtada em um dia.", usuario=operador.user, devedor=processo_pago.credor,
        tipo_devedor=ValorAReceber.DEVEDOR_SERVIDOR,
    )
    assert valor.natureza == ValorAReceber.ACERTO_REGULAR and valor.estado == "a_receber"
    assert valor.rotulo_relatorio == "Devolução"


def test_desconto_em_folha_so_para_servidor_com_autorizacao(operador, builder, processo_pago):
    servidor = builder.credor(tipo="PF")
    valor = services.criar_valor_a_receber(
        processo=processo_pago, motivo=ValorAReceber.MOTIVO_MULTA_JUROS_ATRASO, valor=Decimal("40.00"),
        descricao="Multa por atraso.", usuario=operador.user, devedor=servidor,
        tipo_devedor=ValorAReceber.DEVEDOR_SERVIDOR,
    )
    services.dispensar_contraditorio(valor, justificativa="Servidor reconheceu.", ciente=True, usuario=operador.user)
    assert valor.rotulo_relatorio == "Ressarcimento"
    with pytest.raises(ValidationError, match="CLT art. 462"):
        services.registrar_recebimento(valor, valor="40.00", data=HOJE, comprovante=pdf_upload("c.pdf"),
                                       usuario=operador.user, forma=DevolucaoProcessual.FORMA_DESCONTO_FOLHA)
    services.anexar_autorizacao_desconto(valor, arquivo=pdf_upload("termo.pdf"), usuario=operador.user)
    services.registrar_recebimento(valor, valor="40.00", data=HOJE, comprovante=pdf_upload("contracheque.pdf"),
                                   usuario=operador.user, forma=DevolucaoProcessual.FORMA_DESCONTO_FOLHA)
    assert _estado(valor) == "recebido"

    credor = _irregularidade(processo_pago, operador.user, valor="10.00")
    with pytest.raises(ValidationError, match="só se aplica a servidor"):
        services.anexar_autorizacao_desconto(credor, arquivo=pdf_upload("t.pdf"), usuario=operador.user)


def test_compensacao_so_em_pagamento_ao_mesmo_credor(operador, builder, processo_pago):
    valor = services.criar_valor_a_receber(
        processo=processo_pago, motivo=ValorAReceber.MOTIVO_CANCELAMENTO_APOS_PAGAMENTO, valor=Decimal("80.00"),
        descricao="Serviço não prestado.", usuario=operador.user, devedor=processo_pago.credor,
    )
    outro = builder.criar(EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO)
    with pytest.raises(ValidationError, match="próprio devedor"):
        services.registrar_recebimento(valor, valor="80.00", data=HOJE, comprovante=pdf_upload("c.pdf"),
                                       usuario=operador.user, forma=DevolucaoProcessual.FORMA_COMPENSACAO,
                                       processo_compensacao=outro)
    mesmo = builder.criar(EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO, credor=processo_pago.credor)
    services.registrar_recebimento(valor, valor="80.00", data=HOJE, comprovante=pdf_upload("c.pdf"),
                                   usuario=operador.user, forma=DevolucaoProcessual.FORMA_COMPENSACAO,
                                   processo_compensacao=mesmo)
    assert _estado(valor) == "recebido"


def test_cancelar_so_sem_recebimentos(operador, processo_pago):
    valor = _irregularidade(processo_pago, operador.user)
    services.dispensar_contraditorio(valor, justificativa="Reconhecido.", ciente=True, usuario=operador.user)
    services.registrar_recebimento(valor, valor="10.00", data=HOJE, comprovante=pdf_upload("c.pdf"),
                                   usuario=operador.user)
    with pytest.raises(ValidationError, match="recebimentos registrados"):
        services.cancelar(valor, justificativa="engano", usuario=operador.user)


# ---------------------------------------------------------------------------------------------------
# Segregação e acesso
# ---------------------------------------------------------------------------------------------------
def test_devedor_nao_age_sobre_o_proprio_valor(builder, persona_factory, processo_pago):
    servidor = persona_factory("servidor", grupos=["FUNCIONARIO(A) CONTAS A PAGAR"])
    credor = builder.credor(tipo="PF", usuario=servidor.user)
    with pytest.raises(PermissionDenied):
        services.criar_valor_a_receber(
            processo=processo_pago, motivo=ValorAReceber.MOTIVO_GLOSA_PRESTACAO, valor=Decimal("5.00"),
            descricao="Glosa.", usuario=servidor.user, devedor=credor,
        )


def test_acesso_por_papel(personas, operador, processo_pago):
    valor = _irregularidade(processo_pago, operador.user)
    assert personas["sem_permissao"].get(reverse("valores_receber:lista")).status_code == 403
    assert personas["contador"].get(reverse("valores_receber:lista")).status_code == 200
    assert personas["conselheiro"].get(reverse("valores_receber:detalhe", args=[valor.pk])).status_code == 200
    assert personas["contador"].get(reverse("valores_receber:novo")).status_code == 403
    assert operador.get(reverse("valores_receber:lista") + "?em_aberto=true&natureza=irregularidade").status_code == 200


# ---------------------------------------------------------------------------------------------------
# Contingência: ajuste fora do fluxo, com aprovação e trilha
# ---------------------------------------------------------------------------------------------------
def _aprovar_contingencia(contingencia, personas):
    """Aprova cada etapa da cadeia com o aprovador dela; devolve a mensagem de erro da aplicação, se houver."""
    from django.core.exceptions import ValidationError

    from apps.pagamentos import contingencias

    por_etapa = {"aprovar_supervisor": "supervisor", "aprovar_ordenador": "ordenador",
                 "aprovar_contador": "contador", "aprovar_conselho": "conselheiro"}
    while (etapa := contingencias.etapa_da_vez(contingencia)) is not None:
        try:
            contingencias.aprovar(contingencia, personas[por_etapa[etapa]].user, "ok")
        except ValidationError as exc:
            return " ".join(exc.messages)
    return None


def test_contingencia_ajusta_valor_e_quita_quando_cobre(operador, personas, processo_pago):
    valor = _irregularidade(processo_pago, operador.user, valor="300.00")
    services.dispensar_contraditorio(valor, justificativa="Reconhecido.", ciente=True, usuario=operador.user)
    services.registrar_recebimento(valor, valor="250.00", data=HOJE, comprovante=pdf_upload("c.pdf"),
                                   usuario=operador.user)
    resposta = operador.post(reverse("valores_receber:contingencia_action", args=[valor.pk]),
                             {"valor": "250.00", "justificativa": "Credor comprovou que 50,00 eram devidos."})
    assert resposta.status_code == 302
    contingencia = valor.contingencias.get()
    assert contingencia.processo_id == processo_pago.pk
    assert _aprovar_contingencia(contingencia, personas) is None
    assert _estado(valor) == "recebido" and valor.valor == Decimal("250.00")


def test_contingencia_nao_baixa_valor_abaixo_do_recebido(operador, personas, processo_pago):
    valor = _irregularidade(processo_pago, operador.user, valor="300.00")
    services.dispensar_contraditorio(valor, justificativa="Reconhecido.", ciente=True, usuario=operador.user)
    services.registrar_recebimento(valor, valor="200.00", data=HOJE, comprovante=pdf_upload("c.pdf"),
                                   usuario=operador.user)
    contingencia, _ = services.abrir_contingencia_de_ajuste(
        valor, ajuste={"valor": "100.00"}, justificativa="x", usuario=operador.user)
    assert "abaixo do que já foi recebido" in _aprovar_contingencia(contingencia, personas)
    assert _estado(valor) == "a_receber" and valor.valor == Decimal("300.00")


# ---------------------------------------------------------------------------------------------------
# Geração automática pelos fluxos de origem
# ---------------------------------------------------------------------------------------------------
def test_cancelamento_de_processo_pago_entra_como_valor_recebido(operador, processo_pago):
    from apps.pagamentos.services.cancelamentos import registrar_cancelamento_processo

    registrar_cancelamento_processo(processo_pago, "Serviço não prestado.", operador.user, dados_devolucao={
        "valor_devolvido": processo_pago.valor_liquido, "data_devolucao": HOJE, "comprovante": pdf_upload("gru.pdf"),
    })
    valor = ValorAReceber.objects.get(processo_origem=processo_pago)
    assert valor.motivo == ValorAReceber.MOTIVO_CANCELAMENTO_APOS_PAGAMENTO
    assert valor.estado == "recebido" and valor.gerado_automaticamente
    assert valor.devedor == processo_pago.credor


def test_encargos_de_atraso_abrem_irregularidade_sem_responsavel(processo_pago, operador):
    from apps.valores_receber.receptores import ao_registrar_encargos_de_atraso

    recolhimento = SimpleNamespace(pk=77, processo_recolhimento=processo_pago, codigo_imposto=None,
                                   competencia=date(2026, 11, 1))
    valor = ao_registrar_encargos_de_atraso(recolhimento=recolhimento, valor=Decimal("18.40"), usuario=operador.user)
    assert valor.estado == "apurado" and valor.devedor is None
    assert valor.motivo == ValorAReceber.MOTIVO_MULTA_JUROS_ATRASO and valor.tipo_devedor == "servidor"
    assert "11/2026" in valor.descricao

    # Guia substituída: atualiza o mesmo registro; guia sem encargos descarta.
    assert ao_registrar_encargos_de_atraso(recolhimento=recolhimento, valor=Decimal("20.00")).pk == valor.pk
    assert _estado(valor) == "apurado" and valor.valor == Decimal("20.00")
    ao_registrar_encargos_de_atraso(recolhimento=recolhimento, valor=Decimal(0))
    assert _estado(valor) == "cancelado"
    assert ValorAReceber.objects.count() == 1


# ---------------------------------------------------------------------------------------------------
# Bordas e controles (lacunas apontadas pelo teste de mutação — docs/qualidade/avaliacao_estrutura_testes.md §5.1)
# ---------------------------------------------------------------------------------------------------
def _valor_do_servidor(builder, persona_factory, processo, operador):
    servidor = persona_factory("servidor_devedor", grupos=["FUNCIONARIO(A) CONTAS A PAGAR"])
    credor = builder.credor(tipo="PF", usuario=servidor.user)
    valor = services.criar_valor_a_receber(
        processo=processo, motivo=ValorAReceber.MOTIVO_DIARIA_NAO_UTILIZADA, valor=Decimal("90.00"),
        descricao="Diária não utilizada.", usuario=operador.user, devedor=credor,
        tipo_devedor=ValorAReceber.DEVEDOR_SERVIDOR,
    )
    return servidor, valor


def test_devedor_nao_registra_recebimento_do_proprio_valor(builder, persona_factory, operador, processo_pago):
    servidor, valor = _valor_do_servidor(builder, persona_factory, processo_pago, operador)
    with pytest.raises(PermissionDenied):
        services.registrar_recebimento(valor, valor="90.00", data=HOJE, comprovante=pdf_upload("c.pdf"),
                                       usuario=servidor.user)
    assert not valor.recebimentos.exists()
    # Recebimento automático (gerado pelo fluxo de origem) não passa pela segregação.
    services.registrar_recebimento(valor, valor="90.00", data=HOJE, comprovante=pdf_upload("c.pdf"),
                                   usuario=servidor.user, automatico=True)
    assert _estado(valor) == "recebido"


def test_recebimento_de_valor_zero_e_recusado(operador, processo_pago):
    valor = _irregularidade(processo_pago, operador.user)
    services.dispensar_contraditorio(valor, justificativa="Reconhecido.", ciente=True, usuario=operador.user)
    with pytest.raises(ValidationError, match="Informe o valor recebido"):
        services.registrar_recebimento(valor, valor="0.00", data=HOJE, comprovante=pdf_upload("c.pdf"),
                                       usuario=operador.user)
    assert not valor.recebimentos.exists()


def test_apuracao_so_e_editavel_antes_da_cobranca(operador, processo_pago):
    valor = _irregularidade(processo_pago, operador.user, valor="300.00")
    services.atualizar_apuracao(valor, {"valor": Decimal("280.00")}, operador.user)
    valor.refresh_from_db()
    assert valor.valor == Decimal("280.00")

    services.dispensar_contraditorio(valor, justificativa="Reconhecido.", ciente=True, usuario=operador.user)
    with pytest.raises(ValidationError, match="durante a apuração"):
        services.atualizar_apuracao(valor, {"valor": Decimal("10.00")}, operador.user)
    valor.refresh_from_db()
    assert valor.valor == Decimal("280.00")


def test_devedor_nao_edita_a_propria_apuracao(builder, persona_factory, operador, processo_pago):
    servidor = persona_factory("servidor_apuracao", grupos=["FUNCIONARIO(A) CONTAS A PAGAR"])
    credor = builder.credor(tipo="PF", usuario=servidor.user)
    valor = _irregularidade(processo_pago, operador.user, devedor=credor)
    with pytest.raises(PermissionDenied):
        services.atualizar_apuracao(valor, {"valor": Decimal("1.00")}, servidor.user)


def test_encargos_zerados_sem_registro_anterior_nao_criam_valor(processo_pago):
    from apps.valores_receber.receptores import ao_registrar_encargos_de_atraso

    recolhimento = SimpleNamespace(pk=78, processo_recolhimento=processo_pago, codigo_imposto=None,
                                   competencia=date(2026, 10, 1))
    assert ao_registrar_encargos_de_atraso(recolhimento=recolhimento, valor=Decimal(0)) is None
    assert not ValorAReceber.objects.exists()
