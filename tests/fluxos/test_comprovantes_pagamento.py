"""Baixa em lote de comprovantes — docs/desenvolvedor/processamento_comprovantes_pagamento.md.

Cobre, chamando as views diretamente, a extração, a sugestão de credor, a
vinculação e a entrega dos arquivos temporários. A limpeza dos temporários fica
em test_limpeza_comprovantes_temporarios.py; o JavaScript do painel, em
tests/e2e/test_painel_comprovantes.py.
"""

import json
import re
from pathlib import Path

import pytest
from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.test import RequestFactory

from apps.cadastros.models import ContasBancarias, Credor
from apps.pagamentos.domain_models import ProcessoStatus
from apps.pagamentos.views.payment.comprovantes.helpers import (
    _extract_comprovante_fields,
    _match_credor_por_contas,
    _match_credor_por_cpf_cnpj,
)
from tests.conftest import pdf_bytes, status_de

pytestmark = [pytest.mark.excecao, pytest.mark.django_db]

NGINX_CONF = Path(settings.BASE_DIR) / "nginx" / "nginx.conf"


def _vincular(user, corpo):
    from apps.pagamentos.views.payment.comprovantes.actions import (
        vincular_comprovantes_action,
    )

    request = RequestFactory().post("/x", data=json.dumps(corpo), content_type="application/json")
    request.user = user
    return vincular_comprovantes_action(request)


# ---------------------------------------------------------------------------
# Vinculação (actions.py)
# ---------------------------------------------------------------------------
class TestVinculacao:
    def test_temp_path_fora_de_temp_e_recusado(self, builder, personas):
        """Um temp_path forjado não pode anexar arquivo arbitrário do storage ao processo."""
        processo = builder.em_status(ProcessoStatus.LANCADO_AGUARDANDO_COMPROVANTE, com_lastro=False)
        alvo = default_storage.save("documentos/outro_processo/sigiloso.pdf", ContentFile(pdf_bytes()))
        corpo = {
            "processo_id": processo.pk,
            "comprovantes": [{"temp_path": alvo, "valor_pago": str(processo.valor_liquido)}],
        }

        resposta = _vincular(personas["operador"].user, corpo)

        assert json.loads(resposta.content)["sucesso"] is False
        assert not processo.documentos.exists(), "Arquivo fora de temp/ foi anexado ao processo."

    def test_falha_do_turnpike_vira_json_e_nao_erro_500(self, builder, personas):
        """ValidationError do turnpike deve voltar como {"sucesso": false, "erro": ...}."""
        processo = builder.em_status(ProcessoStatus.LANCADO_AGUARDANDO_COMPROVANTE, com_lastro=False)
        corpo = {
            "processo_id": processo.pk,
            # Arquivo inexistente: nada é gravado e o turnpike reprova (sem comprovante).
            "comprovantes": [{"temp_path": "temp/temp_comprovante_inexistente_pag1.pdf", "valor_pago": "1.00"}],
        }

        resposta = _vincular(personas["operador"].user, corpo)

        dados = json.loads(resposta.content)
        assert dados["sucesso"] is False
        assert dados["erro"]
        assert status_de(processo) == ProcessoStatus.LANCADO_AGUARDANDO_COMPROVANTE

    def test_comprovante_ausente_e_informado_ao_operador(self, builder, personas):
        """Um comprovante selecionado cujo arquivo sumiu não pode ser descartado em silêncio."""
        processo = builder.em_status(ProcessoStatus.LANCADO_AGUARDANDO_COMPROVANTE, com_lastro=False)
        ausente = "temp/temp_comprovante_sumiu_pag3.pdf"
        corpo = {
            "processo_id": processo.pk,
            "comprovantes": [{"temp_path": ausente, "valor_pago": str(processo.valor_liquido)}],
        }

        resposta = _vincular(personas["operador"].user, corpo)

        dados = json.loads(resposta.content)
        assert dados["sucesso"] is False
        assert ausente in dados["erro"] or "pag3" in dados["erro"]


    def test_vinculacao_pela_rota_http(self, builder, personas):
        """Fluxo do painel: POST JSON na rota real leva o processo a PAGO - EM CONFERÊNCIA."""
        from django.urls import reverse

        processo = builder.em_status(ProcessoStatus.LANCADO_AGUARDANDO_COMPROVANTE, com_lastro=False)
        builder.documento_orcamentario(processo)
        temp = default_storage.save("temp/temp_comprovante_abcd1234_pag1.pdf", ContentFile(pdf_bytes()))
        corpo = {
            "processo_id": processo.pk,
            "comprovantes": [{"temp_path": temp, "valor_pago": str(processo.valor_liquido),
                              "data_pagamento": "2026-02-20", "numero_comprovante": "999"}],
        }

        resposta = personas["operador"].post(
            reverse("pagamentos:api_vincular_comprovantes"), data=json.dumps(corpo), content_type="application/json"
        )

        assert resposta.status_code == 200
        assert resposta.json()["sucesso"] is True
        assert status_de(processo) == ProcessoStatus.PAGO_EM_CONFERENCIA
        comprovante = processo.comprovantes_pagamento.get()
        assert comprovante.tipo is not None and comprovante.numero_comprovante == "999"
        assert not default_storage.exists(temp)

    def test_baixa_concorrente_e_recusada_sob_lock(self, builder, personas, monkeypatch):
        """BUG-035: outra requisição baixa o processo entre a checagem inicial e a gravação."""
        from apps.pagamentos.domain_models import StatusChoicesProcesso
        from apps.pagamentos.views.payment.comprovantes import actions

        processo = builder.em_status(ProcessoStatus.LANCADO_AGUARDANDO_COMPROVANTE, com_lastro=False)
        temp = default_storage.save("temp/temp_comprovante_conc1234_pag1.pdf", ContentFile(pdf_bytes()))
        validar_original = actions._validar_comprovantes

        def validar_e_simular_concorrente(comprovantes):
            pago = StatusChoicesProcesso.objects.get_or_create(opcao_status=ProcessoStatus.PAGO_EM_CONFERENCIA)[0]
            type(processo).objects.filter(pk=processo.pk).update(status=pago)
            return validar_original(comprovantes)

        monkeypatch.setattr(actions, "_validar_comprovantes", validar_e_simular_concorrente)
        corpo = {"processo_id": processo.pk,
                 "comprovantes": [{"temp_path": temp, "valor_pago": str(processo.valor_liquido)}]}

        dados = json.loads(_vincular(personas["operador"].user, corpo).content)

        assert dados["sucesso"] is False
        assert "já foi baixado" in dados["erro"]
        assert not processo.comprovantes_pagamento.exists()

    def test_processo_inexistente_responde_json(self, personas):
        resposta = _vincular(personas["operador"].user, {"processo_id": 999999, "comprovantes": [{"temp_path": "x"}]})

        assert resposta.status_code == 200
        assert json.loads(resposta.content) == {"sucesso": False, "erro": "Processo #999999 não encontrado."}


# ---------------------------------------------------------------------------
# Limites do PDF do banco (BUG-041)
# ---------------------------------------------------------------------------
class TestLimitesDoFatiamento:
    def _fatiar(self, persona, conteudo, nome="banco.pdf"):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.urls import reverse

        return persona.post(
            reverse("pagamentos:api_fatiar_comprovantes"),
            {"pdf_banco": SimpleUploadedFile(nome, conteudo, content_type="application/pdf"), "modo": "manual"},
        ).json()

    def test_arquivo_que_nao_e_pdf_e_recusado(self, personas):
        dados = self._fatiar(personas["operador"], b"isto nao e um pdf" * 50, nome="falso.pdf")
        assert dados["sucesso"] is False and "não é um PDF" in dados["erro"]

    def test_pdf_acima_do_tamanho_maximo_e_recusado(self, personas, settings):
        settings.COMPROVANTES_MAX_BYTES = 100
        dados = self._fatiar(personas["operador"], pdf_bytes())
        assert dados["sucesso"] is False and "limite" in dados["erro"]

    def test_pdf_acima_do_limite_de_paginas_e_recusado(self, personas, settings):
        settings.COMPROVANTES_MAX_PAGINAS = 2
        dados = self._fatiar(personas["operador"], pdf_bytes(paginas=3))
        assert dados["sucesso"] is False and "3 páginas" in dados["erro"]

    def test_pdf_dentro_dos_limites_e_fatiado(self, personas, settings):
        settings.COMPROVANTES_MAX_PAGINAS = 2
        dados = self._fatiar(personas["operador"], pdf_bytes(paginas=2))
        assert dados["sucesso"] is True and len(dados["comprovantes"]) == 2
        for item in dados["comprovantes"]:
            default_storage.delete(item["temp_path"])


# ---------------------------------------------------------------------------
# Extração e sugestão de credor (helpers.py)
# ---------------------------------------------------------------------------
class TestSugestaoDeCredor:
    def test_agencia_com_digito_verificador_x(self):
        campos = _extract_comprovante_fields("FAVORECIDO AGENCIA: 1234-X CONTA: 12.345-6 VALOR: 10,00")
        assert campos["contas"] == [("1234-X", "12.345-6")]

    def test_rotulos_com_acento_ou_caixa_mista(self):
        campos = _extract_comprovante_fields("Agência: 1234-5 Conta: 98765-0")
        assert campos["contas"] == [("1234-5", "98765-0")]

    def test_cpf_cnpj_cadastrado_sem_mascara(self, builder):
        credor = builder.credor(cpf_cnpj="12345678000195", tipo="PJ")
        encontrado, _ = _match_credor_por_cpf_cnpj(["12.345.678/0001-95"], "", Credor)
        assert encontrado == credor

    def test_agencia_cadastrada_em_formato_diferente(self, builder):
        credor = builder.credor()
        ContasBancarias.objects.create(titular=credor, agencia="12345", conta="987650")
        encontrado, _ = _match_credor_por_contas([("1234-5", "98765-0")], "", "", ContasBancarias)
        assert encontrado == credor


# ---------------------------------------------------------------------------
# Entrega dos arquivos temporários
# ---------------------------------------------------------------------------
class TestArquivosTemporarios:
    def test_url_do_temporario_nao_depende_de_media_interno(self):
        """A pré-visualização usa default_storage.url; com /media/ 'internal' no nginx, ela responde 404."""
        from commons.shared.pdf_tools import split_pdf_to_temp_pages

        paginas = split_pdf_to_temp_pages(ContentFile(pdf_bytes(), name="banco.pdf"))
        url = paginas[0]["url"]
        bloco_media = re.search(r"location\s+/media/\s*\{(.*?)\}", NGINX_CONF.read_text(), re.DOTALL)
        media_interno = bool(bloco_media and re.search(r"\binternal\s*;", bloco_media.group(1)))

        assert not (media_interno and url.startswith(settings.MEDIA_URL)), (
            f"{url} é servida pelo location /media/ marcado como internal no nginx."
        )

    def test_temporario_e_entregue_por_x_accel_ao_operador(self, personas):
        """A view autenticada valida a permissão e delega a entrega ao nginx (/media/ internal)."""
        from commons.shared.pdf_tools import split_pdf_to_temp_pages

        pagina = split_pdf_to_temp_pages(ContentFile(pdf_bytes(), name="banco.pdf"))[0]

        resposta = personas["operador"].get(pagina["url"])

        assert resposta.status_code == 200
        assert resposta["X-Accel-Redirect"] == "/media/" + pagina["temp_path"]

    def test_temporario_exige_permissao_de_operador(self, personas):
        from commons.shared.pdf_tools import split_pdf_to_temp_pages

        pagina = split_pdf_to_temp_pages(ContentFile(pdf_bytes(), name="banco.pdf"))[0]

        assert personas["sem_permissao"].get(pagina["url"]).status_code == 403

    @pytest.mark.parametrize("nome", ["sigiloso.pdf", "temp_comprovante_x.txt"])
    def test_temporario_recusa_nome_fora_do_padrao(self, personas, nome):
        from django.urls import reverse

        url = reverse("pagamentos:comprovante_temporario_detail", args=[nome])
        assert personas["operador"].get(url).status_code == 404
