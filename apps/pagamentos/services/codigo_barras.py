"""Extração da linha digitável de boletos anexados ao processo.

Usada na etapa de lançamento bancário, onde a linha digitável é de fato necessária
(docs/fluxos/pagamentos.md), e no cadastro, para ler o boleto enviado no upload.
"""

import logging
import re

from django.db import transaction
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from apps.pagamentos.domain_models import Boleto_Bancario, DocumentoProcesso
from commons.shared.text_tools import normalize_text

logger = logging.getLogger(__name__)


def processar_pdf_boleto(pdf_file):
    """Localiza linha digitável válida em PDF de boleto/arrecadação."""
    leitor = PdfReader(pdf_file)
    texto = " ".join([pagina.extract_text() for pagina in leitor.pages if pagina.extract_text()])
    texto = re.sub(r"\s+", " ", texto)

    padrao = r"(?<!\d)(?:\d[\s\.\-]*){47,55}(?!\d)"
    candidatos = re.findall(padrao, texto)

    for candidato in candidatos:
        numeros = re.sub(r"\D", "", candidato)

        codigo_encontrado = None
        if len(numeros) == 48 and numeros.startswith("8") or len(numeros) == 47:
            codigo_encontrado = numeros
        elif 47 < len(numeros) <= 55:
            codigo_encontrado = numeros[-47:]

        if codigo_encontrado:
            return {
                "codigo_barras": codigo_encontrado,
                "valor": 0,
                "vencimento": "",
            }

    raise ValueError("Linha digitavel valida nao encontrada no PDF.")


def documento_eh_boleto_bancario(documento: DocumentoProcesso) -> bool:
    """Indica se o tipo documental corresponde a BOLETO BANCÁRIO."""
    if not documento.tipo:
        return False
    return normalize_text(documento.tipo.tipo_documento) == "BOLETO BANCARIO"


def extrair_e_persistir_codigo_barras(documento: DocumentoProcesso) -> bool:
    """Extrai e grava a linha digitável de um documento-boleto.

    Promove o ``DocumentoProcesso`` a ``Boleto_Bancario`` (herança multi-tabela) quando
    necessário. Retorna ``True`` se gravou; não propaga exceções de leitura do PDF.
    """
    if not documento.arquivo:
        return False
    try:
        with documento.arquivo.open("rb") as arquivo_pdf:
            dados = processar_pdf_boleto(arquivo_pdf) or {}
        codigo_barras = (dados.get("codigo_barras") or "").strip()
        if not codigo_barras:
            return False
        with transaction.atomic():
            boleto = Boleto_Bancario.objects.filter(pk=documento.pk).first()
            if boleto is None:
                boleto = Boleto_Bancario(
                    pk=documento.pk,
                    documentoprocesso_ptr=documento,
                    processo=documento.processo,
                    tipo=documento.tipo,
                    ordem=documento.ordem,
                    arquivo=documento.arquivo,
                    imutavel=documento.imutavel,
                    codigo_barras=codigo_barras,
                )
                boleto.save(force_insert=True)
            else:
                boleto.codigo_barras = codigo_barras
                boleto.save(update_fields=["codigo_barras"])
        return True
    except (PdfReadError, OSError, TypeError, ValueError):
        logger.exception("Falha ao extrair código de barras do documento %s", documento.pk)
        return False


def extrair_codigos_barras_do_processo(processo) -> tuple[int, int]:
    """Extrai a linha digitável de todos os boletos com arquivo do processo.

    Retorna ``(total_de_boletos, extraidos_com_sucesso)``.
    """
    documentos = (
        processo.documentos.select_related("tipo")
        .filter(arquivo__isnull=False)
        .exclude(arquivo="")
    )
    boletos = [doc for doc in documentos if documento_eh_boleto_bancario(doc)]
    sucessos = sum(1 for doc in boletos if extrair_e_persistir_codigo_barras(doc))
    return len(boletos), sucessos
