"""Valores a receber: cada recusa e correção do fluxo, com a mensagem que o operador vê.

Complementa test_valores_a_receber.py (caminhos principais) com as validações de cadastro, apuração,
notificação, defesa, cobrança sem contraditório, recebimento e ajuste por contingência, e com a
guia de encargos que chega quando o valor já está em cobrança.
"""

from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.urls import reverse
from django.utils import timezone

from apps.pagamentos.domain_models import DevolucaoProcessual, EstadoProcesso
from apps.valores_receber import services
from apps.valores_receber.models import ValorAReceber
from tests.conftest import mensagens, pdf_upload

pytestmark = pytest.mark.django_db

HOJE = timezone.localdate()


@pytest.fixture
def operador(personas):
    return personas["operador"]


@pytest.fixture
def processo_pago(builder):
    return builder.em_status(EstadoProcesso.PAGO_EM_CONFERENCIA)


def _irregularidade(processo, usuario, valor="300.00"):
    return services.criar_valor_a_receber(
        processo=processo, motivo=ValorAReceber.MOTIVO_PAGAMENTO_A_MAIOR, valor=Decimal(valor),
        descricao="Pagamento em duplicidade.", usuario=usuario, devedor=processo.credor)


def _em_cobranca(processo, usuario, valor="300.00"):
    obj = _irregularidade(processo, usuario, valor)
    services.dispensar_contraditorio(obj, justificativa="Credor reconheceu.", ciente=True, usuario=usuario)
    obj.refresh_from_db()
    return obj


def _receber(obj, usuario, **extra):
    dados = {"valor": "10.00", "data": HOJE, "comprovante": pdf_upload("c.pdf"), "usuario": usuario}
    dados.update(extra)
    return services.registrar_recebimento(obj, **dados)


# ------------------------------------------------------------------------------------- cadastro
class TestCadastro:
    def test_descricao_obrigatoria(self, operador, processo_pago):
        with pytest.raises(ValidationError, match="Descreva o que aconteceu"):
            services.criar_valor_a_receber(processo=processo_pago, motivo=ValorAReceber.MOTIVO_PAGAMENTO_A_MAIOR,
                                           valor=Decimal("10.00"), descricao="  ", usuario=operador.user)

    def test_acerto_regular_exige_quem_devolve(self, operador, processo_pago):
        with pytest.raises(ValidationError, match="Informe quem devolve"):
            services.criar_valor_a_receber(processo=processo_pago, motivo=ValorAReceber.MOTIVO_DIARIA_NAO_UTILIZADA,
                                           valor=Decimal("50.00"), descricao="Diária não usada.",
                                           usuario=operador.user)
        assert not ValorAReceber.objects.exists()

    def test_tela_de_cadastro_mostra_o_erro(self, operador, processo_pago):
        resposta = operador.post(reverse("valores_receber:novo"), {
            "processo_origem": processo_pago.pk, "motivo": "pagamento_a_maior", "natureza": "irregularidade",
            "tipo_devedor": "credor", "devedor": processo_pago.credor_id, "valor": "", "descricao": "x",
        })
        assert resposta.status_code == 200 and not ValorAReceber.objects.exists()


# ------------------------------------------------------------------------------------- apuração
class TestApuracao:
    def test_corrige_durante_a_apuracao(self, operador, processo_pago):
        obj = _irregularidade(processo_pago, operador.user)
        services.atualizar_apuracao(obj, {"valor": Decimal("280.00"), "descricao": "Diferença conferida no extrato."},
                                    operador.user)
        obj.refresh_from_db()
        assert obj.valor == Decimal("280.00") and "extrato" in obj.descricao

    def test_nao_corrige_depois_de_liberada_a_cobranca(self, operador, processo_pago):
        obj = _em_cobranca(processo_pago, operador.user)
        with pytest.raises(ValidationError, match="durante a apuração"):
            services.atualizar_apuracao(obj, {"valor": Decimal("1.00")}, operador.user)

    def test_correcao_nao_pode_tornar_o_operador_devedor(self, builder, persona_factory, processo_pago):
        servidor = persona_factory("servidor_x", grupos=["FUNCIONARIO(A) CONTAS A PAGAR"])
        credor_do_servidor = builder.credor(tipo="PF", usuario=servidor.user)
        obj = _irregularidade(processo_pago, servidor.user)
        with pytest.raises(PermissionDenied):
            services.atualizar_apuracao(obj, {"devedor": credor_do_servidor}, servidor.user)
        obj.refresh_from_db()
        assert obj.devedor_id == processo_pago.credor_id


# ------------------------------------------------------------------------------- contraditório
class TestContraditorio:
    def test_prazo_anterior_a_notificacao(self, operador, processo_pago):
        obj = _irregularidade(processo_pago, operador.user)
        with pytest.raises(ValidationError, match="anterior à notificação"):
            services.notificar(obj, notificacao=pdf_upload("n.pdf"), notificado_em=HOJE,
                               prazo_defesa=HOJE - timedelta(days=1), usuario=operador.user)

    def test_notificar_sem_documento_nem_datas(self, operador, processo_pago):
        obj = _irregularidade(processo_pago, operador.user)
        with pytest.raises(ValidationError) as erro:
            services.notificar(obj, notificacao=None, notificado_em=None, prazo_defesa=None, usuario=operador.user)
        texto = " ".join(erro.value.messages)
        assert "Anexe a notificação" in texto and "data da notificação" in texto and "prazo para a defesa" in texto

    def test_defesa_sem_arquivo_e_sem_data(self, operador, processo_pago):
        obj = _irregularidade(processo_pago, operador.user)
        services.notificar(obj, notificacao=pdf_upload("n.pdf"), notificado_em=HOJE,
                           prazo_defesa=HOJE + timedelta(days=5), usuario=operador.user)
        with pytest.raises(ValidationError) as erro:
            services.registrar_defesa(obj, defesa=None, recebida_em=None, usuario=operador.user)
        assert "Anexe a defesa" in " ".join(erro.value.messages)

    def test_decisao_exige_fundamentacao(self, operador, personas, processo_pago):
        obj = _irregularidade(processo_pago, operador.user)
        services.notificar(obj, notificacao=pdf_upload("n.pdf"), notificado_em=HOJE - timedelta(days=20),
                           prazo_defesa=HOJE - timedelta(days=5), usuario=operador.user)
        with pytest.raises(ValidationError, match="Fundamente"):
            services.decidir_defesa(obj, acolher=False, fundamentacao=" ", usuario=personas["ordenador"].user)

    def test_dispensa_exige_ciencia_e_justificativa(self, operador, processo_pago):
        obj = _irregularidade(processo_pago, operador.user)
        with pytest.raises(ValidationError, match="Confirme que está ciente"):
            services.dispensar_contraditorio(obj, justificativa="Reconheceu.", ciente=False, usuario=operador.user)
        with pytest.raises(ValidationError, match="Justifique"):
            services.dispensar_contraditorio(obj, justificativa="", ciente=True, usuario=operador.user)
        obj.refresh_from_db()
        assert obj.estado == "apurado"

    def test_dispensa_fica_registrada_como_aviso_reconhecido(self, operador, processo_pago):
        from commons.workflow.models import AvisoReconhecido

        obj = _em_cobranca(processo_pago, operador.user)
        assert AvisoReconhecido.objects.filter(object_id=processo_pago.pk).exists()
        assert AvisoReconhecido.objects.filter(object_id=obj.pk).exists()

    def test_tela_de_dispensa_sem_ciencia_avisa(self, operador, processo_pago):
        obj = _irregularidade(processo_pago, operador.user)
        resposta = operador.post(reverse("valores_receber:dispensar_contraditorio_action", args=[obj.pk]),
                                 {"justificativa": "Reconheceu."}, follow=True)
        assert "ciente" in " ".join(mensagens(resposta)).lower()
        obj.refresh_from_db()
        assert obj.estado == "apurado"


# ------------------------------------------------------------------------------------ recebimento
class TestRecebimento:
    @pytest.mark.parametrize(("extra", "mensagem"), [
        ({"valor": "0"}, "Informe o valor recebido"),
        ({"valor": "301.00"}, "passa do saldo"),
        ({"comprovante": None}, "Anexe o comprovante"),
        ({"data": None}, "Informe a data"),
        ({"forma": DevolucaoProcessual.FORMA_COMPENSACAO}, "processo de pagamento em que o valor foi compensado"),
    ])
    def test_recusas(self, operador, processo_pago, extra, mensagem):
        obj = _em_cobranca(processo_pago, operador.user)
        with pytest.raises(ValidationError, match=mensagem):
            _receber(obj, operador.user, **extra)
        assert not obj.recebimentos.exists()

    def test_varios_erros_de_uma_vez(self, operador, processo_pago):
        obj = _em_cobranca(processo_pago, operador.user)
        with pytest.raises(ValidationError) as erro:
            _receber(obj, operador.user, valor="0", comprovante=None, data=None)
        assert len(erro.value.messages) == 3

    def test_parcelas_ate_quitar(self, operador, processo_pago):
        obj = _em_cobranca(processo_pago, operador.user, valor="30.00")
        for _ in range(2):
            _receber(obj, operador.user)
            obj.refresh_from_db()
            assert obj.estado == "a_receber"
        _receber(obj, operador.user)
        obj.refresh_from_db()
        assert obj.estado == "recebido" and obj.saldo_a_receber == 0
        with pytest.raises(ValidationError):
            _receber(obj, operador.user, valor="1.00")

    def test_autorizacao_de_desconto_exige_arquivo(self, operador, builder, processo_pago):
        servidor = builder.credor(tipo="PF")
        obj = services.criar_valor_a_receber(
            processo=processo_pago, motivo=ValorAReceber.MOTIVO_MULTA_JUROS_ATRASO, valor=Decimal("40.00"),
            descricao="Multa por atraso.", usuario=operador.user, devedor=servidor,
            tipo_devedor=ValorAReceber.DEVEDOR_SERVIDOR)
        with pytest.raises(ValidationError, match="Anexe o termo"):
            services.anexar_autorizacao_desconto(obj, arquivo=None, usuario=operador.user)


# ---------------------------------------------------------------------------------- contingência
class TestAjustePorContingencia:
    def test_sem_campos_nao_abre(self, operador, processo_pago):
        obj = _em_cobranca(processo_pago, operador.user)
        with pytest.raises(ValidationError, match="ao menos um campo"):
            services.abrir_contingencia_de_ajuste(obj, ajuste={"valor": "", "outro": "x"}, justificativa="x",
                                                  usuario=operador.user)

    def test_valor_quitado_nao_muda(self, operador, processo_pago):
        obj = _em_cobranca(processo_pago, operador.user, valor="10.00")
        _receber(obj, operador.user)
        contingencia = SimpleNamespace(pk=1, solicitante=operador.user)
        with pytest.raises(ValidationError, match="Registre a diferença como novo valor a receber"):
            services.aplicar_ajuste_por_contingencia(obj, {"valor": "20.00"}, contingencia)

    def test_campo_estranho_e_ignorado(self, operador, processo_pago):
        obj = _em_cobranca(processo_pago, operador.user)
        contingencia = SimpleNamespace(pk=1, solicitante=operador.user)
        with pytest.raises(ValidationError, match="Nenhum campo"):
            services.aplicar_ajuste_por_contingencia(obj, {"estado": "recebido"}, contingencia)


# ----------------------------------------------------------------------------- encargos de atraso
class TestEncargosDeAtraso:
    def _recolhimento(self, processo):
        from datetime import date

        return SimpleNamespace(pk=91, processo_recolhimento=processo, codigo_imposto=None,
                               competencia=date(2026, 10, 1))

    def test_guia_sem_encargos_nao_cria_nada(self, processo_pago):
        from apps.valores_receber.receptores import ao_registrar_encargos_de_atraso

        assert ao_registrar_encargos_de_atraso(recolhimento=self._recolhimento(processo_pago), valor=Decimal(0)) \
            is None
        assert not ValorAReceber.objects.exists()

    def test_guia_nova_nao_mexe_em_valor_ja_em_cobranca(self, operador, builder, processo_pago):
        from apps.valores_receber.receptores import ao_registrar_encargos_de_atraso

        recolhimento = self._recolhimento(processo_pago)
        obj = ao_registrar_encargos_de_atraso(recolhimento=recolhimento, valor=Decimal("12.00"))
        servidor = builder.credor(tipo="PF")
        services.atualizar_apuracao(obj, {"devedor": servidor}, operador.user)
        services.dispensar_contraditorio(obj, justificativa="Servidor reconheceu.", ciente=True,
                                         usuario=operador.user)
        mesmo = ao_registrar_encargos_de_atraso(recolhimento=recolhimento, valor=Decimal("99.00"))
        assert mesmo.pk == obj.pk
        obj.refresh_from_db()
        assert obj.valor == Decimal("12.00") and obj.estado == "a_receber"

    def test_registro_cancelado_nao_e_reaproveitado(self, processo_pago):
        from apps.valores_receber.receptores import ao_registrar_encargos_de_atraso

        recolhimento = self._recolhimento(processo_pago)
        primeiro = ao_registrar_encargos_de_atraso(recolhimento=recolhimento, valor=Decimal("5.00"))
        ao_registrar_encargos_de_atraso(recolhimento=recolhimento, valor=Decimal(0))
        segundo = ao_registrar_encargos_de_atraso(recolhimento=recolhimento, valor=Decimal("7.00"))
        assert segundo.pk != primeiro.pk and segundo.estado == "apurado"
        assert ValorAReceber.objects.count() == 2
