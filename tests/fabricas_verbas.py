"""Fábricas de verbas indenizatórias compartilhadas pelos testes."""

import uuid
from datetime import date, timedelta
from decimal import Decimal

from apps.verbas_indenizatorias.models import Diaria, MeiosDeTransporte

_seq = {"n": 0}


def veiculo_proprio():
    meio, _ = MeiosDeTransporte.objects.get_or_create(meio_de_transporte="VEICULO PROPRIO")
    if not meio.gera_reembolso_combustivel:
        meio.gera_reembolso_combustivel = True
        meio.save(update_fields=["gera_reembolso_combustivel"])
    return meio


def diaria_veiculo_proprio(beneficiario, *, estado=None, processo=None, saida=None, meio=None, **campos):
    """Diária com veículo próprio (dá direito a reembolso de combustível), em datas que não colidem."""
    from commons.workflow.carga import posicionar

    _seq["n"] += 1
    saida = saida or date(2030, 1, 1) + timedelta(days=_seq["n"] * 7)
    diaria = Diaria(
        processo=processo, beneficiario=beneficiario, tipo_solicitacao="INICIAL",
        data_saida=saida, data_retorno=saida + timedelta(days=1),
        cidade_origem="FLORIANOPOLIS", cidade_destino="CHAPECO",
        objetivo=f"Fiscalização {uuid.uuid4().hex[:4]}", quantidade_diarias=Decimal("1.5"),
        meio_de_transporte=meio or veiculo_proprio(), valor_total=Decimal("450.00"), **campos,
    )
    if estado:
        diaria._bypass_domain_seal = True
        posicionar(diaria, estado)
        diaria._bypass_domain_seal = False
    else:
        diaria.save()
    return diaria


def dados_trechos(linhas, *, existentes=0):
    """POST do formset de trechos do reembolso: ``linhas`` = [dict(origem, destino, data[, id, DELETE])]."""
    dados = {
        "trechos-TOTAL_FORMS": str(len(linhas)),
        "trechos-INITIAL_FORMS": str(existentes),
        "trechos-MIN_NUM_FORMS": "0",
        "trechos-MAX_NUM_FORMS": "1000",
    }
    for i, linha in enumerate(linhas):
        dados[f"trechos-{i}-ordem"] = str(linha.get("ordem", i + 1))
        for chave, valor in linha.items():
            if chave == "ordem":
                continue
            if chave == "DELETE":
                if valor:
                    dados[f"trechos-{i}-DELETE"] = "on"
                continue
            dados[f"trechos-{i}-{chave}"] = valor.isoformat() if hasattr(valor, "isoformat") else str(valor)
    return dados


def ida_e_volta(diaria):
    return [
        {"origem": diaria.cidade_origem, "destino": diaria.cidade_destino, "data": diaria.data_saida},
        {"origem": diaria.cidade_destino, "destino": diaria.cidade_origem, "data": diaria.data_retorno},
    ]
