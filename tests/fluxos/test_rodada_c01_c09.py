"""Achados da segunda rodada real com agentes Claude (C01 + C09, todos os setores, 08/12/2026).

1. O agrupamento leva o reembolso (e toda verba) a "enviada para pagamento": antes ficava REVISADA.
2. O processo de verbas já nasce com a PCD e o requerimento do reembolso, que traz o cálculo.
3. A conferência do processo do reembolso espera a prestação da diária dele ser aceita (regra decidida:
   "igual à diária").
4. A recusa registrada aparece como sucesso, não como erro.
5. O Termo de Autorização traz quem autorizou, a data e a cidade da instalação (ORGAO_CIDADE).
"""

import io
from decimal import Decimal

from django.urls import reverse
from pypdf import PdfReader

from apps.pagamentos.domain_models import EstadoProcesso
from apps.verbas_indenizatorias.constants import EstadoVerba
from apps.verbas_indenizatorias.models import (
    PrestacaoContasDiaria,
    ReembolsoCombustivel,
    TrechoReembolso,
)
from commons.workflow.api import get_workflow
from commons.workflow.carga import posicionar
from tests.conftest import mensagens
from tests.fabricas_verbas import diaria_veiculo_proprio


def _texto_pdf(conteudo):
    return " ".join(pagina.extract_text() or "" for pagina in PdfReader(io.BytesIO(conteudo)).pages)


def _reembolso_revisado(builder, *, diaria_estado=EstadoVerba.REVISADA):
    diaria = diaria_veiculo_proprio(builder.credor(tipo="PF"), estado=diaria_estado)
    reembolso = ReembolsoCombustivel.objects.create(
        diaria=diaria, numero_sequencial="R-1", preco_combustivel=Decimal("6.350"), distancia_km=Decimal(1100),
    )
    TrechoReembolso.objects.create(reembolso=reembolso, ordem=1, origem="Florianópolis", destino="Chapecó",
                                   data=diaria.data_saida)
    posicionar(reembolso, EstadoVerba.REVISADA)
    return diaria, reembolso


class TestAgruparReembolso:
    def test_reembolso_agrupado_sai_de_revisada_e_processo_tem_o_requerimento(self, settings, builder, personas):
        settings.VERBAS_PERCENTUAL_REEMBOLSO_COMBUSTIVEL = "20"
        _, reembolso = _reembolso_revisado(builder)
        resposta = personas["operador"].post(
            reverse("verbas_indenizatorias:agrupar_verbas_detail", args=["reembolso"]),
            {"verbas_selecionadas": [reembolso.pk]}, follow=True)
        assert resposta.status_code == 200, mensagens(resposta)
        reembolso.refresh_from_db()
        assert reembolso.processo is not None
        assert reembolso.estado == EstadoVerba.ENVIADA_PAGAMENTO

        documento = reembolso.processo.documentos.get(tipo__tipo_documento="REQUERIMENTO DE REEMBOLSO DE COMBUSTÍVEL")
        with documento.arquivo.open("rb") as arquivo:
            texto = _texto_pdf(arquivo.read())
        assert "1.100,00 km" in texto and "6,350" in texto and "20,00%" in texto
        assert "Florianópolis -> Chapecó" in texto

    def test_processo_da_diaria_ja_nasce_com_a_pcd(self, builder, personas):
        diaria = diaria_veiculo_proprio(builder.credor(tipo="PF"), estado=EstadoVerba.REVISADA)
        personas["operador"].post(reverse("verbas_indenizatorias:agrupar_verbas_detail", args=["diaria"]),
                                  {"verbas_selecionadas": [diaria.pk]})
        diaria.refresh_from_db()
        assert diaria.processo.documentos.filter(tipo__tipo_documento__icontains="PCD").exists()


def test_conferencia_do_processo_do_reembolso_espera_a_prestacao_da_diaria(builder):
    diaria, reembolso = _reembolso_revisado(builder)
    posicionar(diaria, EstadoVerba.PAGA)
    processo = builder.em_status(EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO, tipo="VERBAS INDENIZATÓRIAS")
    reembolso.processo = processo
    reembolso.save()
    posicionar(processo, EstadoProcesso.PAGO_EM_CONFERENCIA)

    def bloqueios():
        return [b for b in get_workflow(processo).verificar(processo, "conferir") if "prestação de contas" in b]

    assert bloqueios() and f"#{diaria.pk}" in bloqueios()[0]
    prestacao = PrestacaoContasDiaria.objects.create(diaria=diaria)
    posicionar(prestacao, PrestacaoContasDiaria.ESTADO_ACEITA)
    assert not bloqueios()


def test_recusa_registrada_aparece_como_sucesso(builder, personas):
    from django.contrib.messages import constants

    from apps.pagamentos.domain_models import TiposDePendencias

    processo = builder.em_status(EstadoProcesso.A_PAGAR_ENVIADO_PARA_AUTORIZACAO)
    tipo, _ = TiposDePendencias.objects.get_or_create(tipo_pendencia="DOCUMENTAÇÃO INCOMPLETA")
    resposta = personas["ordenador"].post(reverse("pagamentos:recusar_autorizacao_action", args=[processo.pk]),
                                          {"tipo": tipo.pk, "descricao": "Falta a certidão do FGTS."}, follow=True)
    niveis = {m.level for m in resposta.context["messages"]}
    assert constants.ERROR not in niveis


def test_termo_de_autorizacao_traz_quem_autorizou_data_e_cidade(settings, builder, personas):
    from apps.pagamentos.pdf_generators import AutorizacaoDocument

    settings.ORGAO_CIDADE = "Florianópolis"
    processo = builder.em_status(EstadoProcesso.A_PAGAR_ENVIADO_PARA_AUTORIZACAO)
    ordenador = personas["ordenador"].user
    get_workflow(processo).executar(processo, "autorizar", ordenador)
    nome = ordenador.get_full_name() or ordenador.get_username()
    texto = _texto_pdf(AutorizacaoDocument(processo, letterhead_path="").generate())
    assert "Florianópolis," in texto and nome in texto and "Autorização registrada no sistema" in texto


class TestVencimentoPadrao:
    """Nota sem boleto nem vencimento (regra decidida: prazo padrão configurável da instalação)."""

    def _form(self, builder, data_vencimento=""):
        from apps.pagamentos.forms import ProcessoForm

        return ProcessoForm({
            "credor": builder.credor().pk, "tipo_pagamento": builder.tipo_pagamento().pk,
            "forma_pagamento": builder.forma_pagamento().pk, "data_vencimento": data_vencimento,
        })

    def test_sem_prazo_configurado_o_vencimento_continua_obrigatorio(self, settings, builder):
        settings.PAGAMENTOS_VENCIMENTO_PADRAO_DIAS = 0
        form = self._form(builder)
        assert not form.is_valid() and "data_vencimento" in form.errors

    def test_com_prazo_configurado_aplica_entrada_mais_n_dias(self, settings, builder):
        import datetime

        from django.utils import timezone

        settings.PAGAMENTOS_VENCIMENTO_PADRAO_DIAS = 10
        form = self._form(builder)
        assert form.is_valid(), form.errors
        assert form.cleaned_data["data_vencimento"] == timezone.localdate() + datetime.timedelta(days=10)
        informado = self._form(builder, "2099-01-31")
        assert informado.is_valid() and str(informado.cleaned_data["data_vencimento"]) == "2099-01-31"
