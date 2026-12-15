"""Contingência sobre a diária: campos corrigíveis e aplicação dos dados propostos.

O ciclo de vida (abrir, aprovar, rejeitar, concluir) é o geral, em ``apps/pagamentos/contingencias.py``
(``workflows/contingencia.yaml``). Registrado como aplicador em ``workflow_regras`` deste app.
"""

import logging

from django.core.exceptions import ValidationError

from apps.verbas_indenizatorias.models import _CAMPOS_PERMITIDOS_CONTINGENCIA_DIARIA

logger = logging.getLogger(__name__)


def _normalizar(diaria, campo, valor):
    if campo not in _CAMPOS_PERMITIDOS_CONTINGENCIA_DIARIA:
        raise ValidationError(
            f"O campo '{campo}' não pode ser retificado via contingência. "
            f"Campos permitidos: {', '.join(sorted(_CAMPOS_PERMITIDOS_CONTINGENCIA_DIARIA))}."
        )
    valor = str(valor).strip() if valor is not None else ""
    if not campo.endswith("_id"):
        return valor
    # Chave estrangeira: o valor proposto precisa apontar para um registro existente.
    relacionado = diaria._meta.get_field(campo[:-3]).related_model
    try:
        valor = int(valor)
    except (TypeError, ValueError):
        raise ValidationError(f"Valor proposto inválido para '{campo}': informe o código numérico do registro.")
    if not relacionado._default_manager.filter(pk=valor).exists():
        raise ValidationError(f"Valor proposto inválido para '{campo}': registro #{valor} não encontrado.")
    return valor


def preparar_contingencia_diaria(diaria, dados_propostos):
    """Valida os campos propostos e guarda os valores atuais da diária."""
    dados = {campo: _normalizar(diaria, campo, valor) for campo, valor in dados_propostos.items()}
    anteriores = {campo: getattr(diaria, campo, None) for campo in dados}
    return dados, {c: (v if isinstance(v, (int, type(None))) else str(v)) for c, v in anteriores.items()}


def aplicar_contingencia_diaria(contingencia):
    """Aplica os campos aprovados à diária, contornando o selo de forma controlada."""
    diaria = contingencia.alvo
    campos = []
    for campo, valor in contingencia.dados_propostos.items():
        setattr(diaria, campo, _normalizar(diaria, campo, valor))
        campos.append(campo)
    diaria._bypass_domain_seal = True
    try:
        diaria.save(update_fields=campos)
    finally:
        diaria._bypass_domain_seal = False
    logger.info("mutation=aplicar_contingencia_diaria contingencia_id=%s diaria_id=%s campos=%s",
                contingencia.pk, diaria.pk, ",".join(campos))


__all__ = ["aplicar_contingencia_diaria", "preparar_contingencia_diaria"]
