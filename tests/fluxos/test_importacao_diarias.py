"""Importação de diárias em lote (CSV/XLSX): prévia, validação por linha e confirmação.

Serviço: ``apps/verbas_indenizatorias/services/diarias_importacao.py``.
"""

import io
from datetime import date
from decimal import Decimal

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

from apps.verbas_indenizatorias.constants import EstadoVerba
from apps.verbas_indenizatorias.models import Diaria
from apps.verbas_indenizatorias.services import diarias_importacao as imp

pytestmark = pytest.mark.django_db

CABECALHO = (
    "NOME_BENEFICIARIO,DATA_SOLICITACAO,DATA_SAIDA,DATA_RETORNO,CIDADE_ORIGEM,CIDADE_DESTINO,"
    "OBJETIVO,TIPO_SOLICITACAO"
)


def _csv(*linhas, cabecalho=CABECALHO, encoding="utf-8"):
    conteudo = "\n".join((cabecalho, *linhas)) + "\n"
    return SimpleUploadedFile(
        "diarias.csv", conteudo.encode(encoding), content_type="text/csv"
    )


def _xlsx(linhas, cabecalho=None):
    from openpyxl import Workbook

    cabecalho = cabecalho or CABECALHO.split(",")

    wb = Workbook()
    aba = wb.active
    aba.append(cabecalho)
    for linha in linhas:
        aba.append(linha)
    buf = io.BytesIO()
    wb.save(buf)
    return SimpleUploadedFile("diarias.xlsx", buf.getvalue())


@pytest.fixture
def beneficiaria(builder):
    return builder.credor(tipo="PF", nome="Maria Fiscal da Silva")


class TestPrevia:
    def test_csv_valido_gera_previa_com_quantidade(self, beneficiaria):
        arquivo = _csv(
            "Maria Fiscal da Silva,01/03/2026,10/03/2026,12/03/2026,Florianópolis,Lages,Fiscalização,INICIAL",
            "maria fiscal,,2026-03-20,2026-03-20,Florianópolis,Joinville,Reunião,COMPLEMENTAR",
        )
        resultado = imp.preview_diarias_lote(arquivo)
        assert resultado["erros"] == []
        primeira, segunda = resultado["preview"]
        assert primeira["beneficiario_id"] == beneficiaria.pk
        assert (
            primeira["quantidade_diarias"] == "2.5"
        )  # 2 dias + meia diária da inicial
        assert primeira["data_solicitacao"] == "2026-03-01"
        assert (
            segunda["quantidade_diarias"] == "0"
        )  # complementar não soma a meia diária
        assert (
            segunda["data_solicitacao"] == timezone.localdate().isoformat()
        )  # vazia: hoje
        assert segunda["tipo_solicitacao"] == "COMPLEMENTAR"

    def test_csv_latin1_e_aceito(self, beneficiaria):
        arquivo = _csv(
            "Maria Fiscal da Silva,,10/03/2026,11/03/2026,São José,Chapecó,Fiscalização,",
            encoding="latin-1",
        )
        resultado = imp.preview_diarias_lote(arquivo)
        assert resultado["erros"] == []
        assert resultado["preview"][0]["cidade_origem"] == "São José"
        assert (
            resultado["preview"][0]["tipo_solicitacao"] == "INICIAL"
        )  # vazio: inicial

    def test_cabecalho_incompleto_e_recusado(self):
        resultado = imp.preview_diarias_lote(
            _csv("x,y", cabecalho="NOME_BENEFICIARIO,DATA_SAIDA")
        )
        assert resultado["preview"] == []
        assert len(resultado["erros"]) == 1 and "DATA_RETORNO" in resultado["erros"][0]

    @pytest.mark.parametrize(
        "linha, trecho",
        [
            (
                "Fulano Inexistente,,10/03/2026,11/03/2026,A,B,C,INICIAL",
                "não encontrado",
            ),
            (
                "Maria Fiscal da Silva,,10-03-2026,11/03/2026,A,B,C,INICIAL",
                "DATA_SAIDA invalida",
            ),
            ("Maria Fiscal da Silva,,,11/03/2026,A,B,C,INICIAL", "obrigatorias"),
            (
                "Maria Fiscal da Silva,,12/03/2026,11/03/2026,A,B,C,INICIAL",
                "nao pode ser anterior",
            ),
        ],
    )
    def test_linha_invalida_vira_erro_e_as_demais_seguem(
        self, beneficiaria, linha, trecho
    ):
        valida = "Maria Fiscal da Silva,,10/03/2026,11/03/2026,A,B,C,INICIAL"
        resultado = imp.preview_diarias_lote(_csv(valida, linha))
        assert len(resultado["preview"]) == 1
        assert len(resultado["erros"]) == 1
        assert resultado["erros"][0].startswith("Linha 3:")
        assert trecho in resultado["erros"][0].replace(
            "nao encontrado", "não encontrado"
        )

    def test_xlsx_com_datas_nativas_e_linhas_vazias(self, beneficiaria):
        arquivo = _xlsx(
            [
                [
                    "Maria Fiscal da Silva",
                    date(2026, 3, 1),
                    date(2026, 3, 10),
                    date(2026, 3, 11),
                    "A",
                    "B",
                    "C",
                    "INICIAL",
                ],
                [None, None, None, None, None, None, None, None],
                [
                    "Maria Fiscal da Silva",
                    None,
                    "15/03/2026",
                    "16/03/2026",
                    "A",
                    "B",
                    "C",
                    None,
                ],
            ]
        )
        resultado = imp.preview_diarias_lote(arquivo)
        assert resultado["erros"] == []
        assert [p["data_saida"] for p in resultado["preview"]] == [
            "2026-03-10",
            "2026-03-15",
        ]

    def test_xlsx_sem_coluna_obrigatoria(self):
        arquivo = _xlsx([["x"]], cabecalho=["NOME_BENEFICIARIO"])
        resultado = imp.preview_diarias_lote(arquivo)
        assert "Colunas ausentes" in resultado["erros"][0]

    def test_arquivo_ilegivel_vira_erro(self):
        resultado = imp.preview_diarias_lote(
            SimpleUploadedFile("diarias.xlsx", b"nao e zip")
        )
        assert resultado["preview"] == [] and resultado["erros"][0].startswith(
            "Erro ao ler arquivo"
        )


class TestConfirmacao:
    def _previa(self, beneficiaria):
        return imp.preview_diarias_lote(
            _csv(
                "Maria Fiscal da Silva,01/03/2026,10/03/2026,12/03/2026,Florianópolis,Lages,Fiscalização,INICIAL"
            )
        )["preview"]

    def test_modo_padrao_cria_diaria_solicitada(self, beneficiaria, personas):
        usuario = personas["operador"].user
        resultado = imp.confirmar_diarias_lote(self._previa(beneficiaria), usuario)
        assert resultado == {
            "sucessos": 1,
            "erros": [],
            "modo_solicitacao_assinada": False,
        }
        diaria = Diaria.objects.get(beneficiario=beneficiaria)
        assert diaria.estado == EstadoVerba.SOLICITADA and not diaria.autorizada
        assert diaria.proponente == usuario
        assert diaria.data_saida == date(2026, 3, 10)

    def test_erro_em_um_item_nao_impede_os_demais(self, beneficiaria, personas):
        itens = self._previa(beneficiaria)
        quebrado = dict(itens[0], beneficiario_nome="Quebrado", data_saida="sem-data")
        resultado = imp.confirmar_diarias_lote(
            [quebrado, *itens], personas["operador"].user
        )
        assert resultado["sucessos"] == 1
        assert len(resultado["erros"]) == 1 and resultado["erros"][0].startswith(
            "Quebrado:"
        )

    def test_quantidade_da_previa(self):
        assert imp._calcular_quantidade_preview(
            date(2026, 1, 1), date(2026, 1, 3), None
        ) == Decimal("2.5")
