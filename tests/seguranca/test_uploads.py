"""Uploads: tipo real + extensão coerente em todo caminho de gravação, e Content-Type na entrega."""

import pytest
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.pagamentos.domain_models import DocumentoProcesso, EstadoProcesso
from apps.pagamentos.views.security import resposta_x_accel
from commons.shared.file_validators import (
    tipo_conteudo_por_nome,
    validar_arquivo_seguro,
)
from tests.conftest import pdf_bytes

# Começa como PDF (passa no magic bytes) e traz marcação HTML.
CONTEUDO_MISTO = b"%PDF-1.4\n<html><body>x</body></html>\n"


class TestValidador:
    def test_pdf_com_extensao_pdf_e_aceito(self):
        validar_arquivo_seguro(SimpleUploadedFile("nota.pdf", pdf_bytes()))

    @pytest.mark.parametrize("nome", ["nota.html", "nota.svg", "nota", "nota.pdf.html", "nota.png"])
    def test_extensao_diferente_do_conteudo_e_recusada(self, nome):
        with pytest.raises(ValidationError):
            validar_arquivo_seguro(SimpleUploadedFile(nome, CONTEUDO_MISTO))

    def test_tipo_nao_permitido_e_recusado(self):
        with pytest.raises(ValidationError):
            validar_arquivo_seguro(SimpleUploadedFile("pagina.html", b"<html><body>x</body></html>"))


@pytest.mark.django_db
class TestGravacaoForaDeFormulario:
    """``objects.create`` não roda validadores de campo; o receptor de pre_save roda."""

    def test_create_recusa_arquivo_com_extensao_errada(self, builder):
        processo = builder.em_status(EstadoProcesso.A_EMPENHAR)
        tipo = builder.tipo_documento("OUTROS")
        with pytest.raises(ValidationError):
            DocumentoProcesso.objects.create(
                processo=processo, tipo=tipo, ordem=1, arquivo=SimpleUploadedFile("x.html", CONTEUDO_MISTO),
            )
        assert not DocumentoProcesso.objects.filter(processo=processo, arquivo__endswith=".html").exists()

    def test_create_aceita_pdf(self, builder):
        processo = builder.em_status(EstadoProcesso.A_EMPENHAR)
        tipo = builder.tipo_documento("OUTROS")
        doc = DocumentoProcesso.objects.create(
            processo=processo, tipo=tipo, ordem=1, arquivo=SimpleUploadedFile("x.pdf", pdf_bytes()),
        )
        assert doc.arquivo.name.endswith(".pdf")


class TestEntrega:
    @pytest.mark.parametrize("nome,tipo", [
        ("a/b.pdf", "application/pdf"), ("b.JPG", "image/jpeg"), ("b.jpeg", "image/jpeg"), ("b.png", "image/png"),
    ])
    def test_tipos_aceitos_abrem_no_navegador(self, nome, tipo):
        resposta = resposta_x_accel(nome, nome.split("/")[-1])
        assert resposta["Content-Type"] == tipo
        assert resposta["Content-Disposition"].startswith("inline;")

    @pytest.mark.parametrize("nome", ["antigo.html", "antigo.svg", "sem_extensao"])
    def test_outros_nunca_saem_como_html(self, nome):
        resposta = resposta_x_accel(nome, nome)
        assert resposta["Content-Type"] == "application/octet-stream"
        assert resposta["Content-Disposition"].startswith("attachment;")

    def test_mapa_de_tipos(self):
        assert tipo_conteudo_por_nome("x.html") is None
