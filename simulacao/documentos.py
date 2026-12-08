"""PDFs fictícios descritos nos casos do acervo.

Uso avulso:  python -m simulacao.documentos [pasta_do_acervo]   (escreve em <acervo>/documentos/)

A simulação chama ``pdf_do_documento`` para gerar cada PDF em memória. Todo PDF leva a marca
"DOCUMENTO FICTÍCIO" para não ser confundido com um documento real. O conteúdo é texto
selecionável, para os agentes lerem com pdfplumber/pypdf (o GeCap já usa os dois).
"""

from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

import yaml
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

_MARCA = None


def _marca_dagua():
    """PNG transparente com "DOCUMENTO FICTÍCIO" na diagonal (gerado uma vez)."""
    global _MARCA
    if _MARCA is None:
        import io

        from PIL import Image, ImageDraw, ImageFont

        img = Image.new("RGBA", (1240, 1754), (0, 0, 0, 0))
        texto = Image.new("RGBA", (1600, 200), (0, 0, 0, 0))
        try:
            fonte = ImageFont.truetype("DejaVuSans-Bold.ttf", 120)
        except OSError:
            fonte = ImageFont.load_default()
        ImageDraw.Draw(texto).text((20, 20), "DOCUMENTO FICTÍCIO", font=fonte, fill=(217, 26, 26, 40))
        texto = texto.rotate(35, expand=True)
        img.alpha_composite(texto, ((img.width - texto.width) // 2, (img.height - texto.height) // 2))
        buf = io.BytesIO()
        img.save(buf, "PNG")
        buf.seek(0)
        _MARCA = buf
    _MARCA.seek(0)
    return _MARCA

ROTULOS = {
    "cnpj": "CNPJ", "cpf": "CPF", "iss": "ISS", "inss": "INSS", "pix": "PIX",
    "IRRF_CSLL_PIS_COFINS": "IRRF/CSLL/PIS/COFINS",
    "numero": "Número", "serie": "Série", "data_emissao": "Data de emissão", "data": "Data",
    "discriminacao": "Discriminação", "municipio": "Município", "municipio_prestacao": "Município da prestação",
    "retencoes": "Retenções", "valor_servicos": "Valor dos serviços", "valor_liquido": "Valor líquido",
    "beneficiario": "Beneficiário", "linha_digitavel": "Linha digitável", "destinatario": "Destinatário",
    "periodo": "Período", "ocorrencias": "Ocorrências", "observacao": "Observação", "aprovado_por": "Aprovado por",
    "data_aprovacao": "Data de aprovação", "referencia": "Referência", "consumo_kwh": "Consumo (kWh)",
    "unidade_consumidora": "Unidade consumidora", "servidora": "Servidora", "servidor": "Servidor",
    "atividades": "Atividades", "assinatura": "Assinatura", "passageiro": "Passageiro", "trecho": "Trecho",
    "cnd_federal_validade": "CND federal - validade", "crf_fgts_validade": "CRF/FGTS - validade",
    "cndt_trabalhista_validade": "CNDT trabalhista - validade", "valor_total": "Valor total", "itens": "Itens",
}


def rotulo(chave: str) -> str:
    if chave in ROTULOS:
        return ROTULOS[chave]
    return chave if chave.isupper() else chave.replace("_", " ").capitalize()


def valor_texto(chave: str, valor) -> str:
    if isinstance(valor, float) or (isinstance(valor, int) and chave.startswith(("valor", "INSS", "ISS", "IRRF"))):
        s = f"{valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
        return f"R$ {s}"
    if isinstance(valor, (dt.date, dt.datetime)):
        return valor.strftime("%d/%m/%Y")
    return str(valor)


def linhas(campos: dict, nivel: int = 0):
    for chave, valor in campos.items():
        prefixo = "    " * nivel
        if isinstance(valor, dict):
            if not valor:
                yield f"{prefixo}{rotulo(chave)}: (nenhuma)"
                continue
            yield f"{prefixo}{rotulo(chave)}:"
            yield from linhas(valor, nivel + 1)
        elif isinstance(valor, list):
            yield f"{prefixo}{rotulo(chave)}:"
            for item in valor:
                yield f"{prefixo}    - {item}"
        else:
            yield f"{prefixo}{rotulo(chave)}: {valor_texto(chave, valor)}"


def pdf_do_documento(modelo: str, campos: dict, caso: str) -> bytes:
    """Bytes de um PDF fictício com o conteúdo do documento."""
    import io

    buf = io.BytesIO()
    desenhar(buf, modelo, campos, caso)
    return buf.getvalue()


def desenhar(destino, modelo: str, campos: dict, caso: str):
    c = canvas.Canvas(destino if not isinstance(destino, Path) else str(destino), pagesize=A4)
    largura, altura = A4
    c.setTitle(f"{modelo} - {caso} (fictício)")
    # Marca d'água como imagem, para não misturar letras soltas no texto extraído pelos agentes
    c.drawImage(ImageReader(_marca_dagua()), 0, 0, largura, altura, mask="auto")
    # Cabeçalho
    c.setFont("Helvetica-Bold", 16)
    c.drawString(20 * mm, altura - 25 * mm, modelo.upper())
    c.setFont("Helvetica", 8)
    c.setFillColor(colors.red)
    c.drawString(20 * mm, altura - 31 * mm, f"DOCUMENTO FICTÍCIO - SIMULAÇÃO GeCap - caso {caso} - sem valor fiscal")
    c.setFillColor(colors.black)
    c.line(20 * mm, altura - 34 * mm, largura - 20 * mm, altura - 34 * mm)
    # Corpo
    y = altura - 44 * mm
    c.setFont("Helvetica", 10)
    for linha in linhas(campos):
        for parte in [linha[i:i + 95] for i in range(0, len(linha), 95)] or [""]:
            if y < 20 * mm:
                c.showPage()
                c.setFont("Helvetica", 10)
                y = altura - 20 * mm
            c.drawString(20 * mm, y, parte)
            y -= 6 * mm
    c.save()


def documentos_do_caso(caso: dict):
    yield from caso.get("documentos", [])
    yield from (caso.get("depois_da_viagem") or {}).get("documentos", [])
    yield from caso.get("despesas_do_suprido", [])
    if caso.get("registro_do_fiscal"):
        yield caso["registro_do_fiscal"]
    for respostas in (caso.get("respostas_do_mundo") or {}).values():
        for resposta in respostas.values():
            if resposta.get("anexo"):
                yield resposta["anexo"]


def main(raiz: Path):
    saida = raiz / "documentos"
    saida.mkdir(exist_ok=True)
    total = 0
    for arquivo in sorted((raiz / "casos").glob("*.yaml")):
        caso = yaml.safe_load(arquivo.read_text(encoding="utf-8"))
        for doc in documentos_do_caso(caso):
            desenhar(saida / doc["arquivo"], doc["modelo"], doc.get("campos", {}), caso["id"])
            total += 1
    print(f"{total} documentos gerados em {saida}")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / "acervo")
