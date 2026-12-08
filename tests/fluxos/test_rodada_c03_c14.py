"""Achados da quarta rodada real com agentes Claude (C03 C05 C08 C10 a C14, 08/12/2026).

(D10, diária sobreposta, já é barrada pela validação do cadastro: só passou porque a rodada não tinha o
C09; agora o C12 declara ``requer: [C09]``.)
1. O termo de auditoria mostra a devolução com "R$" uma vez e o motivo inteiro.
2. Documentos de verbas mostram só o cargo do beneficiário, sem o grupo interno.
"""

import datetime
import io
from decimal import Decimal

from pypdf import PdfReader

from apps.pagamentos.domain_models import EstadoProcesso
from tests.fabricas_verbas import diaria_veiculo_proprio


def _texto_pdf(conteudo):
    return " ".join(pagina.extract_text() or "" for pagina in PdfReader(io.BytesIO(conteudo)).pages)


def test_termo_de_auditoria_mostra_devolucao_sem_r_duplicado_e_motivo_inteiro(builder):
    from apps.pagamentos.pdf_generators import TermoAuditoriaDocument
    from apps.valores_receber.models import ValorAReceber
    from apps.valores_receber.services import registrar_valor_ja_recebido
    from tests.conftest import pdf_upload

    processo = builder.em_status(EstadoProcesso.PAGO_EM_CONFERENCIA)
    motivo = "Devolução automática de saldo remanescente do suprimento #1. Valor gasto: R$ 1967.40."
    registrar_valor_ja_recebido(
        processo=processo, motivo=ValorAReceber.MOTIVO_SALDO_SUPRIMENTO, valor=Decimal("32.60"), descricao=motivo,
        comprovante=pdf_upload("gru.pdf"), data=datetime.date(2030, 2, 5), usuario=None, devedor=processo.credor,
    )
    texto = " ".join(_texto_pdf(TermoAuditoriaDocument(processo, letterhead_path="").generate()).split())
    assert "R$ R$" not in texto and "32,60" in texto and "1967.40" in texto


def test_pcd_mostra_so_o_cargo_sem_o_grupo(builder):
    from apps.cadastros.models import CargosFuncoes
    from apps.verbas_indenizatorias.pdf_generators import PCDDocument

    cargo = CargosFuncoes.objects.create(grupo="GRUPO INTERNO", cargo_funcao="AGENTE FISCAL")
    credor = builder.credor(tipo="PF", cargo_funcao=cargo)
    texto = _texto_pdf(PCDDocument(diaria_veiculo_proprio(credor), letterhead_path="").generate())
    assert "AGENTE FISCAL" in texto and "GRUPO INTERNO" not in texto


def test_modelo_de_relatorio_de_viagem_vem_preenchido_e_so_para_quem_presta_contas(persona_factory, builder):
    """Decisão de 08/12/2026 ("modelo para baixar"): a tela da prestação oferece o relatório de viagem já com os
    dados da diária e uma linha por dia, para o beneficiário completar, assinar e anexar."""
    from django.urls import reverse

    from apps.verbas_indenizatorias.constants import EstadoVerba
    from apps.verbas_indenizatorias.models import Diaria
    from commons.workflow.carga import posicionar

    usuario = persona_factory("viajante")
    credor = builder.credor(tipo="PF", usuario=usuario.user, nome="Lucas Andrade")
    diaria = Diaria(beneficiario=credor, tipo_solicitacao="INICIAL", data_saida=datetime.date(2027, 1, 14),
                    data_retorno=datetime.date(2027, 1, 16), cidade_origem="Blumenau", cidade_destino="Lages",
                    objetivo="Fiscalização de imobiliárias", quantidade_diarias=Decimal("2.5"),
                    valor_total=Decimal("750.00"))
    posicionar(diaria, EstadoVerba.PAGA)
    url = reverse("verbas_indenizatorias:relatorio_viagem_pdf", args=[diaria.pk])

    tela = usuario.get(reverse("verbas_indenizatorias:prestacao_diaria_detail", args=[diaria.pk])).content.decode()
    assert url in tela
    resposta = usuario.get(url)
    assert resposta.status_code == 200 and resposta["Content-Type"] == "application/pdf"
    texto = " ".join(_texto_pdf(resposta.content).split())
    for trecho in ("RELATÓRIO DE VIAGEM", "Lucas Andrade", "Blumenau", "Lages", "Fiscalização de imobiliárias",
                   "14/01/2027", "15/01/2027", "16/01/2027", "Assinatura do beneficiário"):
        assert trecho in texto, trecho

    outro = persona_factory("curioso")
    assert outro.get(url).status_code == 403


def test_relatorio_de_viagem_preenchido_mostra_as_atividades_de_cada_dia(builder):
    from apps.verbas_indenizatorias.pdf_generators import RelatorioViagemDocument

    diaria = diaria_veiculo_proprio(builder.credor(tipo="PF"))
    dia = diaria.data_saida.isoformat()
    texto = _texto_pdf(RelatorioViagemDocument(diaria, letterhead_path="",
                                               atividades={dia: "Reunião na delegacia regional"}).generate())
    assert "Reunião na delegacia regional" in " ".join(texto.split())
