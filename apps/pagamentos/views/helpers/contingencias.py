"""Contingência sobre o processo: campos corrigíveis, normalização e aplicação dos dados propostos.

O ciclo de vida (abrir, aprovar, rejeitar, concluir) está em ``apps/pagamentos/contingencias.py``,
sobre ``workflows/contingencia.yaml``; aqui fica só o que é próprio do processo como alvo.
"""

import logging
from datetime import date, datetime
from decimal import Decimal

from django.core.exceptions import ValidationError

from commons.shared.text_tools import parse_brl_decimal

_CAMPOS_PERMITIDOS_CONTINGENCIA = {
    "valor_bruto",
    "valor_liquido",
    "n_pagamento_siscac",
    "data_vencimento",
    "data_pagamento",
    "observacao",
    "detalhamento",
    "credor_id",
    "forma_pagamento_id",
    "tipo_pagamento_id",
    "conta_id",
    "tag_id",
}
_CAMPOS_ORCAMENTARIOS = {"n_nota_empenho", "data_empenho", "ano_exercicio"}

# Contingência sobre um valor a receber: chaves ``valor_a_receber__<campo>`` em ``dados_propostos``,
# aplicadas por ``apps.valores_receber.services.aplicar_ajuste_por_contingencia``.
PREFIXO_VALOR_A_RECEBER = "valor_a_receber__"
_CAMPOS_VALOR_A_RECEBER = {"valor", "devedor_id", "tipo_devedor", "natureza", "motivo", "descricao", "data_limite"}

logger = logging.getLogger(__name__)


def normalizar_dados_propostos_contingencia(dados_propostos):
    """Normaliza e valida o payload de mudanças da contingência.

    Retorna apenas campos permitidos e converte tipos para evitar erros na
    aplicação final da contingência.
    """
    if not isinstance(dados_propostos, dict):
        return {}

    normalizado = {}
    aliases = {"novo_valor_liquido": "valor_liquido"}
    campos_data = {"data_empenho", "data_vencimento", "data_pagamento"}
    campos_decimal = {"valor_bruto", "valor_liquido"}
    campos_inteiros = {
        "ano_exercicio",
        "credor_id",
        "forma_pagamento_id",
        "tipo_pagamento_id",
        "conta_id",
        "tag_id",
    }

    for campo_raw, valor_raw in dados_propostos.items():
        if campo_raw.startswith(PREFIXO_VALOR_A_RECEBER):
            ajuste = _normalizar_campo_valor_a_receber(campo_raw[len(PREFIXO_VALOR_A_RECEBER):], valor_raw)
            if ajuste is not None:
                normalizado[campo_raw] = ajuste
            continue
        campo = aliases.get(campo_raw, campo_raw)
        if campo not in _CAMPOS_PERMITIDOS_CONTINGENCIA and campo not in _CAMPOS_ORCAMENTARIOS:
            continue

        valor = valor_raw
        if isinstance(valor, str):
            valor = valor.strip()
            if valor == "":
                continue

        if campo in campos_decimal:
            valor_decimal = parse_brl_decimal(valor)
            if valor_decimal is None:
                raise ValidationError(f"Valor inválido para o campo '{campo}'.")
            normalizado[campo] = valor_decimal
            continue

        if campo in campos_data:
            if isinstance(valor, str):
                data_ok = None
                for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
                    try:
                        data_ok = datetime.strptime(valor, fmt).date()  # noqa: DTZ007 — data sem horário, fuso irrelevante
                        break
                    except ValueError as exc:
                        logger.warning(
                            "evento=erro_parse_data_contingencia campo=%s valor=%s formato=%s erro=%s",
                            campo,
                            valor,
                            fmt,
                            exc,
                        )
                        continue
                if data_ok is None:
                    raise ValidationError(f"Data inválida para o campo '{campo}'.")
                normalizado[campo] = data_ok
                continue

            raise ValidationError(f"Data inválida para o campo '{campo}'.")

        if campo in campos_inteiros:
            try:
                normalizado[campo] = int(valor)
            except (TypeError, ValueError):
                raise ValidationError(f"Valor inválido para o campo '{campo}'.")
            continue

        normalizado[campo] = valor

    return normalizado


def _normalizar_campo_valor_a_receber(campo, valor):
    if campo not in _CAMPOS_VALOR_A_RECEBER:
        return None
    if isinstance(valor, str):
        valor = valor.strip()
        if valor == "":
            return None
    if campo == "valor":
        convertido = parse_brl_decimal(valor)
        if convertido is None or convertido <= 0:
            raise ValidationError("Valor inválido para o valor a receber.")
        return convertido
    if campo == "devedor_id":
        try:
            return int(valor)
        except (TypeError, ValueError):
            raise ValidationError("Devedor inválido.")
    if campo == "data_limite":
        if isinstance(valor, date):
            return valor
        for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
            try:
                return datetime.strptime(str(valor), fmt).date()  # noqa: DTZ007
            except ValueError:
                continue
        raise ValidationError("Data inválida para o valor a receber.")
    return str(valor)


def serializar_dados_propostos_contingencia(dados_normalizados):
    """Converte o payload normalizado em valores JSON (Decimal → str, date → ISO).

    ``Contingencia.dados_propostos`` é um JSONField: Decimal e date não são serializáveis.
    Os valores voltam a ser tipados por ``normalizar_dados_propostos_contingencia`` na aplicação.
    """
    serializado = {}
    for campo, valor in dados_normalizados.items():
        if isinstance(valor, Decimal):
            serializado[campo] = str(valor)
        elif isinstance(valor, date):
            serializado[campo] = valor.isoformat()
        else:
            serializado[campo] = valor
    return serializado


def aplicar_contingencia_processo(contingencia):
    """Aplica os dados propostos ao processo (efeito da conclusão); levanta ``ValidationError``.

    Roda dentro da transação da transição: a exceção desfaz as gravações parciais e a conclusão.
    """
    processo = contingencia.alvo
    dados = normalizar_dados_propostos_contingencia(contingencia.dados_propostos)

    if "valor_liquido" in dados:
        novo_valor_liquido = dados["valor_liquido"]
        soma_comprovantes = sum(
            comp.valor_pago for comp in processo.comprovantes_pagamento.all() if comp.valor_pago is not None
        )
        if abs(novo_valor_liquido - Decimal(str(soma_comprovantes))) > Decimal("0.01"):
            raise ValidationError(
                "A contingência não pode ser aprovada. O novo valor líquido proposto não corresponde à "
                "soma dos comprovantes bancários anexados no sistema. O setor responsável deve anexar "
                "os comprovantes restantes antes da aprovação."
            )

    ajuste_valor = {c[len(PREFIXO_VALOR_A_RECEBER):]: v for c, v in dados.items()
                    if c.startswith(PREFIXO_VALOR_A_RECEBER)}
    dados = {c: v for c, v in dados.items() if not c.startswith(PREFIXO_VALOR_A_RECEBER)}
    if ajuste_valor:
        if not contingencia.valor_a_receber_id:
            raise ValidationError("A contingência propõe ajuste de valor a receber, mas não está ligada a um.")
        from apps.valores_receber.services import aplicar_ajuste_por_contingencia

        aplicar_ajuste_por_contingencia(contingencia.valor_a_receber, ajuste_valor, contingencia)

    campos_alterados = []
    campos_orcamentarios = {}
    for campo, valor in dados.items():
        if campo in _CAMPOS_ORCAMENTARIOS:
            campos_orcamentarios[campo] = valor
            continue
        if campo in _CAMPOS_PERMITIDOS_CONTINGENCIA and hasattr(processo, campo):
            setattr(processo, campo, valor)
            campos_alterados.append(campo)

    if not campos_alterados and not campos_orcamentarios and not ajuste_valor:
        raise ValidationError("Nenhum campo válido foi informado para atualização no processo.")

    if campos_orcamentarios:
        processo.registrar_documento_orcamentario(
            numero_nota_empenho=campos_orcamentarios.get("n_nota_empenho", processo.n_nota_empenho),
            data_empenho=campos_orcamentarios.get("data_empenho", processo.data_empenho),
            ano_exercicio=campos_orcamentarios.get("ano_exercicio", processo.ano_exercicio),
        )

    if campos_alterados:
        processo._bypass_domain_seal = True
        try:
            processo.save(update_fields=campos_alterados)
        finally:
            processo._bypass_domain_seal = False


def _valor_atual(processo, campo):
    if campo.startswith(PREFIXO_VALOR_A_RECEBER):
        return None
    valor = getattr(processo, campo, None)
    if isinstance(valor, Decimal):
        return str(valor)
    if isinstance(valor, date):
        return valor.isoformat()
    return valor


def preparar_contingencia_processo(processo, dados_propostos):
    """Normaliza o pedido (JSON: Decimal/date viram texto, BUG-019) e guarda os valores atuais."""
    dados = serializar_dados_propostos_contingencia(normalizar_dados_propostos_contingencia(dados_propostos))
    anteriores = {campo: _valor_atual(processo, campo) for campo in dados}
    return dados, anteriores


__all__ = [
    "PREFIXO_VALOR_A_RECEBER",
    "_CAMPOS_PERMITIDOS_CONTINGENCIA",
    "aplicar_contingencia_processo",
    "normalizar_dados_propostos_contingencia",
    "preparar_contingencia_processo",
    "serializar_dados_propostos_contingencia",
]
