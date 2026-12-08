"""Termo de Prestação de Contas da diária: um só, atualizado (achado da rodada 5 da simulação, casos C23/C24).

O termo é a declaração do beneficiário e lista os comprovantes. Antes, o aceite gerava um segundo termo (em
nome do analista) e cada novo encerramento depois de uma devolução somava mais um, com a lista antiga.
"""

from django.contrib.contenttypes.models import ContentType
from django.urls import reverse

from apps.pagamentos.domain_models import EstadoProcesso
from apps.pagamentos.models import AssinaturaEletronica
from apps.verbas_indenizatorias.constants import EstadoVerba
from apps.verbas_indenizatorias.models import PrestacaoContasDiaria
from commons.workflow.carga import posicionar
from tests.fabricas_verbas import diaria_veiculo_proprio

TERMO = "TERMO DE PRESTAÇÃO DE CONTAS"


def _diaria_paga(builder, beneficiario=None):
    processo = builder.em_status(EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO, tipo="VERBAS INDENIZATÓRIAS")
    credor = builder.credor(tipo="PF", usuario=beneficiario.user) if beneficiario else builder.credor(tipo="PF")
    diaria = diaria_veiculo_proprio(credor, estado=EstadoVerba.PAGA, processo=processo)
    posicionar(processo, EstadoProcesso.PAGO_EM_CONFERENCIA)
    return diaria


def _termos(diaria):
    return diaria.documentos.filter(tipo__tipo_documento=TERMO)


def _rascunhos(diaria):
    return AssinaturaEletronica.objects.filter(
        content_type=ContentType.objects.get_for_model(diaria), object_id=diaria.pk,
        tipo_documento=TERMO, status="RASCUNHO")


def test_devolver_encerrar_de_novo_e_aceitar_deixa_um_termo_so(builder, personas, persona_factory):
    beneficiario = persona_factory("beneficiario_termo")
    diaria = _diaria_paga(builder, beneficiario)
    encerrar = reverse("verbas_indenizatorias:encerrar_prestacao_action", args=[diaria.pk])
    operador = personas["operador"]

    beneficiario.post(encerrar)
    assert _termos(diaria).count() == 1
    prestacao = PrestacaoContasDiaria.objects.get(diaria=diaria)

    operador.post(reverse("verbas_indenizatorias:devolver_prestacao_action", args=[prestacao.pk]),
                  {"justificativa": "Falta o relatório de viagem."})
    beneficiario.post(encerrar)
    assert _termos(diaria).count() == 1  # o termo do novo encerramento substitui o anterior
    assert _rascunhos(diaria).count() == 1

    operador.post(reverse("verbas_indenizatorias:aceitar_prestacao_action", args=[prestacao.pk]))
    prestacao.refresh_from_db()
    assert prestacao.estado == PrestacaoContasDiaria.ESTADO_ACEITA
    assert _termos(diaria).count() == 1  # o aceite não gera outro termo
    assert _rascunhos(diaria).get().criador == beneficiario.user


def test_aceite_sem_encerramento_gera_o_termo(builder, personas):
    diaria = _diaria_paga(builder)
    prestacao = PrestacaoContasDiaria.objects.create(diaria=diaria)

    personas["operador"].post(reverse("verbas_indenizatorias:aceitar_prestacao_action", args=[prestacao.pk]))
    prestacao.refresh_from_db()
    assert prestacao.estado == PrestacaoContasDiaria.ESTADO_ACEITA
    assert _termos(diaria).count() == 1
