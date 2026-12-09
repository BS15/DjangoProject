"""Credores: cadastro e edição pelas telas (com dados bancários) e importação em lote por CSV.

Código: ``apps/cadastros/forms.py``, ``actions.py`` e ``imports.py``.
"""

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.cadastros.forms import CredorEditForm, CredorForm
from apps.cadastros.imports import importar_credores_csv
from apps.cadastros.models import CargosFuncoes, ContasBancarias, Credor
from tests.conftest import mensagens

pytestmark = pytest.mark.django_db

CPF = "52998224725"
CNPJ = "11222333000181"


@pytest.fixture(autouse=True)
def _sem_redirect_https(settings):
    settings.SECURE_SSL_REDIRECT = False


def _dados_novo(**extra):
    dados = {
        "tipo": "PJ",
        "cpf_cnpj": CNPJ,
        "nome": "Limpeza Ltda",
        "email": "fin@limpeza.test",
        "banco": "Banco do Brasil",
        "agencia": "1234-5",
        "conta_numero": "999-1",
    }
    dados.update(extra)
    return dados


class TestFormularios:
    def test_cadastro_com_dados_bancarios_cria_a_conta(self):
        form = CredorForm(_dados_novo())
        assert form.is_valid(), form.errors
        credor = form.save()
        assert (
            credor.conta.banco == "Banco do Brasil" and credor.conta.titular == credor
        )

    def test_cadastro_sem_dados_bancarios_nao_cria_conta(self):
        form = CredorForm(_dados_novo(banco="", agencia="", conta_numero=""))
        assert form.is_valid(), form.errors
        assert form.save().conta is None
        assert not ContasBancarias.objects.exists()

    def test_tipo_e_documento_incoerentes_sao_recusados(self):
        assert not CredorForm(_dados_novo(tipo="PF")).is_valid()

    def test_usuario_ja_vinculado_nao_e_oferecido(self, django_user_model):
        livre = django_user_model.objects.create_user("livre")
        ocupado = django_user_model.objects.create_user("ocupado")
        credor = Credor.objects.create(
            nome="Servidor", cpf_cnpj=CPF, tipo="PF", usuario=ocupado
        )
        assert set(CredorForm().fields["usuario"].queryset) >= {livre}
        assert ocupado not in CredorForm().fields["usuario"].queryset
        # Na edição o usuário do próprio credor continua disponível.
        assert ocupado in CredorEditForm(instance=credor).fields["usuario"].queryset

    def test_edicao_atualiza_cria_e_desvincula_conta(self):
        credor = CredorForm(_dados_novo(banco="", agencia="", conta_numero="")).save()
        dados = {
            "nome": "Limpeza Ltda",
            "banco": "Caixa",
            "agencia": "1",
            "conta_numero": "2",
        }
        CredorEditForm(dados, instance=credor).save()
        credor.refresh_from_db()
        conta = credor.conta
        assert conta.banco == "Caixa"

        form = CredorEditForm(dict(dados, banco="Sicoob"), instance=credor)
        assert form.initial["banco"] == "Caixa"
        form.save()
        conta.refresh_from_db()
        assert conta.banco == "Sicoob" and ContasBancarias.objects.count() == 1

        CredorEditForm({"nome": "Limpeza Ltda"}, instance=credor).save()
        credor.refresh_from_db()
        assert credor.conta is None


class TestTelas:
    def test_cadastrar_editar_e_bloquear(self, personas):
        operador = personas["operador"]
        resposta = operador.post(reverse("cadastros:add_credor_action"), _dados_novo())
        credor = Credor.objects.get(cpf_cnpj=CNPJ)
        assert resposta.url == reverse("cadastros:credor_detail", args=[credor.pk])

        operador.post(
            reverse("cadastros:edit_credor_action", args=[credor.pk]),
            {"nome": "Limpeza e Conservação"},
        )
        credor.refresh_from_db()
        assert credor.nome == "Limpeza e Conservação" and credor.cpf_cnpj == CNPJ

        url = reverse("cadastros:toggle_status_credor_action", args=[credor.pk])
        msgs = mensagens(operador.post(url, follow=True))
        credor.refresh_from_db()
        assert not credor.ativo and any("bloqueado" in m for m in msgs)
        operador.post(url)
        credor.refresh_from_db()
        assert credor.ativo

    def test_cadastro_invalido_e_edicao_invalida(self, personas):
        operador = personas["operador"]
        resposta = operador.post(
            reverse("cadastros:add_credor_action"), _dados_novo(cpf_cnpj="123")
        )
        assert resposta.url == reverse("cadastros:credor_create")
        credor = Credor.objects.create(nome="X", cpf_cnpj=CPF, tipo="PF")
        resposta = operador.post(
            reverse("cadastros:edit_credor_action", args=[credor.pk]),
            {"nome": ""},
            follow=True,
        )
        assert any("Erro ao atualizar" in m for m in mensagens(resposta))

    def test_sem_permissao(self, personas):
        assert (
            personas["sem_permissao"]
            .post(reverse("cadastros:add_credor_action"), {})
            .status_code
            == 403
        )


def _csv(texto, nome="credores.csv"):
    return SimpleUploadedFile(nome, texto.encode("utf-8"), content_type="text/csv")


CSV = (
    "NOME,CPF_CNPJ,GRUPO,CARGO_FUNCAO,BANCO,AGENCIA,CONTA,PIX\n"
    "Maria Servidora,529.982.247-25,SERVIDORES,ANALISTA,BB,1,2,maria@pix\n"
    "Grafica SA,11.222.333/0001-81,,,,,,\n"
)


class TestImportacao:
    def test_importa_pf_e_pj_com_cargo_conta_e_pix(self):
        resultado = importar_credores_csv(_csv(CSV))
        assert resultado == {"sucessos": 2, "erros": []}
        maria = Credor.objects.get(cpf_cnpj=CPF)
        assert maria.tipo == "PF" and maria.chave_pix == "maria@pix"
        assert maria.cargo_funcao == CargosFuncoes.objects.get(
            grupo="SERVIDORES", cargo_funcao="ANALISTA"
        )
        assert maria.conta.banco == "BB"
        assert Credor.objects.get(cpf_cnpj=CNPJ).tipo == "PJ"

    def test_reimportar_nao_duplica(self):
        importar_credores_csv(_csv(CSV))
        importar_credores_csv(_csv(CSV))
        assert Credor.objects.count() == 2 and ContasBancarias.objects.count() == 1

    def test_linha_sem_coluna_obrigatoria_vira_erro(self):
        resultado = importar_credores_csv(_csv("NOME,DOC\nFulano,123\n"))
        assert resultado["sucessos"] == 0 and resultado["erros"][0].startswith("Linha")

    def test_documento_invalido_e_recusado_como_no_cadastro_pela_tela(self):
        resultado = importar_credores_csv(
            _csv("NOME,CPF_CNPJ\nFulano,111.111.111-11\nBeltrano,123\n")
        )
        assert resultado["sucessos"] == 0 and len(resultado["erros"]) == 2
        assert not Credor.objects.exists()

    def test_upload_pela_tela(self, personas):
        resposta = personas["operador"].post(
            reverse("cadastros:importacao_siscac_detail"),
            {"importar_credores": "1", "file_credores": _csv(CSV)},
        )
        assert resposta.context["resultados"]["sucessos"] == 2
        resposta = personas["operador"].post(
            reverse("cadastros:importacao_siscac_detail"), {"importar_credores": "1"}
        )
        assert resposta.context["resultados"]["erros"] == [
            "Nenhum arquivo foi enviado."
        ]
