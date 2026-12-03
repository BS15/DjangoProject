"""Baixa em lote de comprovantes — docs/desenvolvedor/processamento_comprovantes_pagamento.md.

Cobre, isoladas do roteamento (BUG-010), a validação da vinculação e os defeitos
ainda abertos da extração, da sugestão de credor e da entrega dos arquivos
temporários. Os defeitos que vivem só no JavaScript do painel (BUG-033) e os de
operação (BUG-035, BUG-040, BUG-041) não têm reprodução automatizada aqui.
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
        """ValidationError do turnpike volta como {"sucesso": false, "erro": ...} e desfaz a gravação."""
        processo = builder.em_status(ProcessoStatus.LANCADO_AGUARDANDO_COMPROVANTE, com_lastro=False)
        temp = default_storage.save("temp/temp_comprovante_00000034_pag1.pdf", ContentFile(pdf_bytes()))
        corpo = {
            "processo_id": processo.pk,
            # Soma divergente do valor líquido: o turnpike reprova.
            "comprovantes": [{"temp_path": temp, "valor_pago": "1.00"}],
        }

        resposta = _vincular(personas["operador"].user, corpo)

        assert resposta.status_code == 200
        dados = json.loads(resposta.content)
        assert dados["sucesso"] is False
        assert "Soma dos comprovantes" in dados["erro"]
        assert status_de(processo) == ProcessoStatus.LANCADO_AGUARDANDO_COMPROVANTE
        assert not processo.documentos.exists(), "A transação deveria ter sido desfeita."
        assert default_storage.exists(temp), "O temporário deve ser preservado para nova tentativa."

    def test_comprovante_ausente_e_informado_ao_operador(self, builder, personas):
        """Um comprovante selecionado cujo arquivo sumiu não pode ser descartado em silêncio."""
        processo = builder.em_status(ProcessoStatus.LANCADO_AGUARDANDO_COMPROVANTE, com_lastro=False)
        ausente = "temp/temp_comprovante_5a5a5a5a_pag3.pdf"
        corpo = {
            "processo_id": processo.pk,
            "comprovantes": [{"temp_path": ausente, "valor_pago": str(processo.valor_liquido)}],
        }

        resposta = _vincular(personas["operador"].user, corpo)

        dados = json.loads(resposta.content)
        assert dados["sucesso"] is False
        assert ausente in dados["erro"]
        assert not processo.documentos.exists()


# ---------------------------------------------------------------------------
# Extração e sugestão de credor (helpers.py)
# ---------------------------------------------------------------------------
class TestSugestaoDeCredor:
    @pytest.mark.known_bug("BUG-038")
    def test_agencia_com_digito_verificador_x(self):
        campos = _extract_comprovante_fields("FAVORECIDO AGENCIA: 1234-X CONTA: 12.345-6 VALOR: 10,00")
        assert campos["contas"] == [("1234-X", "12.345-6")]

    @pytest.mark.known_bug("BUG-038")
    def test_rotulos_com_acento_ou_caixa_mista(self):
        campos = _extract_comprovante_fields("Agência: 1234-5 Conta: 98765-0")
        assert campos["contas"] == [("1234-5", "98765-0")]

    @pytest.mark.known_bug("BUG-038")
    def test_cpf_cnpj_cadastrado_sem_mascara(self, builder):
        credor = builder.credor(cpf_cnpj="12345678000195", tipo="PJ")
        encontrado, _ = _match_credor_por_cpf_cnpj(["12.345.678/0001-95"], "", Credor)
        assert encontrado == credor

    @pytest.mark.known_bug("BUG-038")
    def test_agencia_cadastrada_em_formato_diferente(self, builder):
        credor = builder.credor()
        ContasBancarias.objects.create(titular=credor, agencia="12345", conta="987650")
        encontrado, _ = _match_credor_por_contas([("1234-5", "98765-0")], "", "", ContasBancarias)
        assert encontrado == credor


# ---------------------------------------------------------------------------
# Entrega dos arquivos temporários
# ---------------------------------------------------------------------------
class TestArquivosTemporarios:
    @pytest.mark.known_bug("BUG-036")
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
