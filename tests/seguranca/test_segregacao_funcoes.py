"""Segregação de funções configurável: autorizador ≠ quem editou o processo; pagador ≠ quem alterou
dados bancários do credor; superusuário sem papéis de workflow quando configurado."""

import pytest

from apps.cadastros.models import ContasBancarias
from apps.pagamentos.domain_models import EstadoProcesso as S
from commons.workflow.excecoes import TransicaoBloqueada
from tests.conftest import avancar

pytestmark = pytest.mark.django_db


def _editar(obj, usuario, **campos):
    for campo, valor in campos.items():
        setattr(obj, campo, valor)
    obj._history_user = usuario
    obj.save()


@pytest.fixture
def ordenador(personas):
    return personas["ordenador"].user


@pytest.fixture
def operador(personas):
    return personas["operador"].user


class TestAutorizadorNaoEditouProcesso:
    def test_desligada_permite(self, settings, builder, ordenador):
        settings.PAGAMENTOS_AUTORIZADOR_NAO_EDITOU_PROCESSO = False
        processo = builder.em_status(S.A_PAGAR_ENVIADO_PARA_AUTORIZACAO)
        _editar(processo, ordenador, detalhamento="ajuste")
        processo.transicionar("autorizar", ordenador)
        assert processo.estado == S.A_PAGAR_AUTORIZADO

    def test_ligada_barra_quem_editou(self, settings, builder, ordenador):
        settings.PAGAMENTOS_AUTORIZADOR_NAO_EDITOU_PROCESSO = True
        processo = builder.em_status(S.A_PAGAR_ENVIADO_PARA_AUTORIZACAO)
        _editar(processo, ordenador, detalhamento="ajuste")
        with pytest.raises(TransicaoBloqueada, match="Segregação de funções"):
            processo.transicionar("autorizar", ordenador)

    def test_ligada_permite_quem_nao_editou(self, settings, builder, ordenador, operador):
        settings.PAGAMENTOS_AUTORIZADOR_NAO_EDITOU_PROCESSO = True
        processo = builder.em_status(S.A_PAGAR_ENVIADO_PARA_AUTORIZACAO)
        _editar(processo, operador, detalhamento="ajuste")
        processo.transicionar("autorizar", ordenador)
        assert processo.estado == S.A_PAGAR_AUTORIZADO

    def test_reautorizar_apos_revogacao_nao_conta_como_edicao(self, settings, builder, ordenador, operador):
        settings.PAGAMENTOS_AUTORIZADOR_NAO_EDITOU_PROCESSO = True
        processo = builder.em_status(S.A_PAGAR_ENVIADO_PARA_AUTORIZACAO)
        processo.transicionar("autorizar", ordenador)
        processo.transicionar("revogar_autorizacao", operador, justificativa="Pagamento adiado.")
        processo.refresh_from_db()
        avancar(processo, S.A_PAGAR_ENVIADO_PARA_AUTORIZACAO, operador)
        processo.transicionar("autorizar", ordenador)
        assert processo.estado == S.A_PAGAR_AUTORIZADO


class TestPagadorNaoAlterouDadosBancarios:
    def test_ligada_barra_quem_trocou_pix(self, settings, builder, operador):
        settings.PAGAMENTOS_PAGADOR_NAO_ALTEROU_DADOS_BANCARIOS = True
        processo = builder.em_status(S.A_PAGAR_AUTORIZADO)
        erros = _verificar_lancar(processo, operador, alterar_pix_por=operador)
        assert any("Segregação de funções" in e for e in erros)

    def test_ligada_barra_quem_editou_conta(self, settings, builder, operador):
        settings.PAGAMENTOS_PAGADOR_NAO_ALTEROU_DADOS_BANCARIOS = True
        processo = builder.em_status(S.A_PAGAR_AUTORIZADO)
        conta = ContasBancarias.objects.create(titular=processo.credor, banco="001", agencia="1", conta="2")
        processo.credor.conta = conta
        processo.credor.save()
        _editar(conta, operador, agencia="9")
        assert any("Segregação de funções" in e for e in _verificar_lancar(processo, operador))

    def test_ligada_permite_outro_operador(self, settings, builder, operador, personas):
        settings.PAGAMENTOS_PAGADOR_NAO_ALTEROU_DADOS_BANCARIOS = True
        processo = builder.em_status(S.A_PAGAR_AUTORIZADO)
        outro = personas["admin"].user
        erros = _verificar_lancar(processo, operador, alterar_pix_por=outro)
        assert not any("Segregação de funções" in e for e in erros)

    def test_alteracao_de_outro_campo_nao_conta(self, settings, builder, operador):
        settings.PAGAMENTOS_PAGADOR_NAO_ALTEROU_DADOS_BANCARIOS = True
        processo = builder.em_status(S.A_PAGAR_AUTORIZADO)
        _editar(processo.credor, operador, telefone="4899999999")
        assert not any("Segregação de funções" in e for e in _verificar_lancar(processo, operador))

    def test_desligada_permite(self, settings, builder, operador):
        settings.PAGAMENTOS_PAGADOR_NAO_ALTEROU_DADOS_BANCARIOS = False
        processo = builder.em_status(S.A_PAGAR_AUTORIZADO)
        erros = _verificar_lancar(processo, operador, alterar_pix_por=operador)
        assert not any("Segregação de funções" in e for e in erros)


def _verificar_lancar(processo, usuario, *, alterar_pix_por=None):
    from apps.pagamentos.workflow_regras import nao_alterou_destino_do_credor

    if alterar_pix_por is not None:
        _editar(processo.credor, alterar_pix_por, chave_pix="nova-chave@exemplo.com")
    return nao_alterou_destino_do_credor(
        processo, ligada_por="PAGAMENTOS_PAGADOR_NAO_ALTEROU_DADOS_BANCARIOS", usuario=usuario)


class TestSuperusuario:
    def test_padrao_superusuario_tem_papeis(self, settings, builder, personas):
        settings.WORKFLOW_SUPERUSUARIO_TEM_PAPEIS = True
        processo = builder.em_status(S.A_PAGAR_ENVIADO_PARA_AUTORIZACAO)
        processo.transicionar("autorizar", personas["admin"].user)
        assert processo.estado == S.A_PAGAR_AUTORIZADO

    def test_desligado_superusuario_nao_opera(self, settings, builder, personas):
        settings.WORKFLOW_SUPERUSUARIO_TEM_PAPEIS = False
        processo = builder.em_status(S.A_PAGAR_ENVIADO_PARA_AUTORIZACAO)
        with pytest.raises(TransicaoBloqueada):
            processo.transicionar("autorizar", personas["admin"].user)

    def test_desligado_superusuario_opera_pelo_grupo(self, settings, builder, personas):
        from django.contrib.auth.models import Group

        settings.WORKFLOW_SUPERUSUARIO_TEM_PAPEIS = False
        admin = personas["admin"].user
        admin.groups.add(Group.objects.get(name="ORDENADOR(A) DE DESPESA"))
        processo = builder.em_status(S.A_PAGAR_ENVIADO_PARA_AUTORIZACAO)
        processo.transicionar("autorizar", admin)
        assert processo.estado == S.A_PAGAR_AUTORIZADO
