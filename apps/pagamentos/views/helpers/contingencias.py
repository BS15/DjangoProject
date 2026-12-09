"""State machine e regras de negocio para contingencias do fluxo financeiro."""

import logging
from datetime import date, datetime
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction

from apps.pagamentos import fluxo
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

_STATUS_CONTINGENCIA_FINAL = {"APROVADA", "REJEITADA"}

# Contingência sobre um valor a receber: chaves ``valor_a_receber__<campo>`` em ``dados_propostos``,
# aplicadas por ``apps.valores_receber.services.aplicar_ajuste_por_contingencia``.
PREFIXO_VALOR_A_RECEBER = "valor_a_receber__"
_CAMPOS_VALOR_A_RECEBER = {"valor", "devedor_id", "tipo_devedor", "natureza", "motivo", "descricao", "data_limite"}

logger = logging.getLogger(__name__)


def determinar_requisitos_contingencia(status_processo):
    """Define quais níveis de aprovação a contingência deve cumprir.

    Retorna ``(exige_ordenador, exige_conselho, exige_contadora)``. Pela pagamentos.md §5 a
    contadora revisa sempre (toda cadeia termina em PENDENTE_CONTADOR):
    - Pré-autorização: Supervisor + revisão contábil
    - Pós-autorização e antes de aprovação final do conselho: Supervisor + Ordenador + revisão contábil
    - Após aprovação do conselho fiscal: Supervisor + Ordenador + Conselho + revisão contábil
    """
    status_norm = status_processo or ""  # código do estado; grupos vêm das etiquetas do YAML

    if status_norm in fluxo.estados_com_etiqueta(fluxo.APROVADO_CONSELHO):
        return True, True, True

    if status_norm in fluxo.estados_com_etiqueta(fluxo.PRE_AUTORIZACAO):
        return False, False, True

    return True, False, True


def proximo_status_contingencia(contingencia):
    """Calcula o próximo estado da contingência após uma aprovação da etapa atual."""
    if contingencia.status == "PENDENTE_SUPERVISOR":
        if contingencia.exige_aprovacao_ordenador:
            return "PENDENTE_ORDENADOR"
        if contingencia.exige_revisao_contadora:
            return "PENDENTE_CONTADOR"
        return "APROVADA"

    if contingencia.status == "PENDENTE_ORDENADOR":
        if contingencia.exige_aprovacao_conselho:
            return "PENDENTE_CONSELHO"
        if contingencia.exige_revisao_contadora:
            return "PENDENTE_CONTADOR"
        return "APROVADA"

    if contingencia.status == "PENDENTE_CONSELHO":
        if contingencia.exige_revisao_contadora:
            return "PENDENTE_CONTADOR"
        return "APROVADA"

    return contingencia.status


def sincronizar_flag_contingencia_processo(processo):
    """Mantém o flag ``em_contingencia`` alinhado com contingências ativas."""
    possui_ativa = processo.contingencias.exclude(status__in=_STATUS_CONTINGENCIA_FINAL).exists()
    if processo.em_contingencia != possui_ativa:
        processo.em_contingencia = possui_ativa
        processo.save(update_fields=["em_contingencia"])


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
        if campo not in _CAMPOS_PERMITIDOS_CONTINGENCIA and campo not in {"n_nota_empenho", "data_empenho", "ano_exercicio"}:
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


class _FalhaAplicacaoContingencia(Exception):
    """Interrompe a transação de aprovação para desfazer tudo o que foi gravado nela."""

    def __init__(self, mensagem):
        super().__init__(mensagem)
        self.mensagem = mensagem


def _aplicar_dados_contingencia(contingencia):
    """Aplica os dados propostos e marca APROVADA; levanta _FalhaAplicacaoContingencia se não puder.

    Deve ser chamada dentro de ``transaction.atomic()``: a exceção desfaz as gravações parciais.
    """
    processo = contingencia.processo
    try:
        dados = normalizar_dados_propostos_contingencia(contingencia.dados_propostos)
    except ValidationError as exc:
        raise _FalhaAplicacaoContingencia(" ".join(exc.messages)) from exc

    if "valor_liquido" in dados:
        novo_valor_liquido = dados["valor_liquido"]
        soma_comprovantes = sum(
            comp.valor_pago for comp in processo.comprovantes_pagamento.all() if comp.valor_pago is not None
        )
        if abs(novo_valor_liquido - Decimal(str(soma_comprovantes))) > Decimal("0.01"):
            raise _FalhaAplicacaoContingencia(
                "A contingência não pode ser aprovada. O novo valor líquido proposto não corresponde à "
                "soma dos comprovantes bancários anexados no sistema. O setor responsável deve anexar "
                "os comprovantes restantes antes da aprovação."
            )

    ajuste_valor = {c[len(PREFIXO_VALOR_A_RECEBER):]: v for c, v in dados.items()
                    if c.startswith(PREFIXO_VALOR_A_RECEBER)}
    dados = {c: v for c, v in dados.items() if not c.startswith(PREFIXO_VALOR_A_RECEBER)}
    if ajuste_valor:
        if not contingencia.valor_a_receber_id:
            raise _FalhaAplicacaoContingencia("A contingência propõe ajuste de valor a receber, mas não está ligada a um.")
        from apps.valores_receber.services import aplicar_ajuste_por_contingencia

        try:
            aplicar_ajuste_por_contingencia(contingencia.valor_a_receber, ajuste_valor, contingencia)
        except ValidationError as exc:
            raise _FalhaAplicacaoContingencia(" ".join(exc.messages)) from exc

    campos_alterados = []
    campos_orcamentarios = {}
    for campo, valor in dados.items():
        if campo in {"n_nota_empenho", "data_empenho", "ano_exercicio"}:
            campos_orcamentarios[campo] = valor
            continue
        if campo in _CAMPOS_PERMITIDOS_CONTINGENCIA and hasattr(processo, campo):
            setattr(processo, campo, valor)
            campos_alterados.append(campo)

    if not campos_alterados and not campos_orcamentarios and not ajuste_valor:
        raise _FalhaAplicacaoContingencia("Nenhum campo válido foi informado para atualização no processo.")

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

    contingencia.status = "APROVADA"
    contingencia.save(update_fields=["status"])
    sincronizar_flag_contingencia_processo(processo)


def abrir_contingencia(*, processo, usuario, justificativa, dados_propostos, valor_a_receber=None):
    """Abre a contingência (normaliza os dados, define a cadeia de aprovação pelo estado do processo).

    Levanta ``ValidationError`` para dados inválidos. Retorna ``(contingencia, cadeia)``.
    """
    from apps.pagamentos.domain_models import Contingencia

    justificativa = (justificativa or "").strip()
    if not justificativa:
        raise ValidationError("A justificativa é obrigatória.")
    # JSONField: Decimal/date são gravados como texto e re-tipados na aplicação (BUG-019).
    dados = serializar_dados_propostos_contingencia(normalizar_dados_propostos_contingencia(dados_propostos))
    exige_ordenador, exige_conselho, exige_contadora = determinar_requisitos_contingencia(processo.estado)
    with transaction.atomic():
        contingencia = Contingencia.objects.create(
            processo=processo, valor_a_receber=valor_a_receber, solicitante=usuario, justificativa=justificativa,
            dados_propostos=dados, status="PENDENTE_SUPERVISOR", exige_aprovacao_ordenador=exige_ordenador,
            exige_aprovacao_conselho=exige_conselho, exige_revisao_contadora=exige_contadora,
        )
        sincronizar_flag_contingencia_processo(processo)
    cadeia = ["Supervisor/Gerência"]
    if exige_ordenador:
        cadeia.append("Ordenador de Despesa")
    if exige_conselho:
        cadeia.append("Conselho Fiscal")
    if exige_contadora:
        cadeia.append("Revisão da Contadora")
    return contingencia, cadeia


def _descartar_alteracoes_em_memoria(contingencia):
    """Após rollback, realinha os objetos em memória com o banco."""
    contingencia.refresh_from_db()
    contingencia.processo.refresh_from_db()


def aplicar_aprovacao_contingencia(contingencia):
    """Aplica uma contingência aprovada ao processo com validações financeiras.

    Quando houver alteração de valor líquido, valida a compatibilidade com os
    comprovantes anexados. A atualização do processo e o encerramento da
    contingência (APROVADA) são atômicos: se a aplicação falhar, nada é gravado.

    Retorna (sucesso: bool, mensagem_erro: str | None).
    """
    try:
        with transaction.atomic():
            _aplicar_dados_contingencia(contingencia)
            # Processo já registrado no sistema de processos: a contingência vira documento complementar.
            from apps.pagamentos.integracao_sistema_processos import achado_posterior

            achado_posterior(contingencia.processo, titulo="Contingência aprovada",
                             texto=f"Contingência #{contingencia.pk}: {contingencia.justificativa}")
    except _FalhaAplicacaoContingencia as falha:
        _descartar_alteracoes_em_memoria(contingencia)
        return False, falha.mensagem
    return True, None


_CAMPOS_APROVACAO_POR_ETAPA = {
    "PENDENTE_SUPERVISOR": ("parecer_supervisor", "aprovado_por_supervisor", "data_aprovacao_supervisor"),
    "PENDENTE_ORDENADOR": ("parecer_ordenador", "aprovado_por_ordenador", "data_aprovacao_ordenador"),
    "PENDENTE_CONSELHO": ("parecer_conselho", "aprovado_por_conselho", "data_aprovacao_conselho"),
}


def processar_aprovacao_contingencia(contingencia, usuario, parecer):
    """
    Executa a lógica de aprovação para a etapa atual da contingência.
    Aplica os campos do aprovador, avança o status, e chama
    aplicar_aprovacao_contingencia quando o fluxo estiver completo.

    Tudo ocorre numa única transação: se a aplicação final falhar, o parecer, o
    avanço de etapa e os dados do processo são desfeitos (a contingência continua
    pendente na mesma etapa).

    Retorna (sucesso: bool, mensagem_erro: str | None).
    Levanta nenhuma exceção — erros de negócio são retornados como (False, msg).
    """
    from django.utils import timezone

    if contingencia.status == "PENDENTE_CONTADOR":
        return False, "A etapa de contador não pode ser processada como aprovação comum. Use a ação de revisão contábil."

    campos = _CAMPOS_APROVACAO_POR_ETAPA.get(contingencia.status)
    if campos is None:
        return False, f"Etapa '{contingencia.status}' não suporta aprovação."

    status_esperado = contingencia.status
    try:
        with transaction.atomic():
            atual = type(contingencia).objects.select_for_update().get(pk=contingencia.pk)
            if atual.status != status_esperado:
                raise _FalhaAplicacaoContingencia(
                    "A contingência mudou de etapa enquanto era analisada. Atualize a página e tente novamente."
                )

            campo_parecer, campo_usuario, campo_data = campos
            setattr(contingencia, campo_parecer, parecer)
            setattr(contingencia, campo_usuario, usuario)
            setattr(contingencia, campo_data, timezone.now())
            contingencia.status = proximo_status_contingencia(contingencia)
            contingencia.save(update_fields=[campo_parecer, campo_usuario, campo_data, "status"])

            if contingencia.status == "APROVADA":
                _aplicar_dados_contingencia(contingencia)
            else:
                sincronizar_flag_contingencia_processo(contingencia.processo)
    except _FalhaAplicacaoContingencia as falha:
        _descartar_alteracoes_em_memoria(contingencia)
        return False, falha.mensagem

    return True, None


def processar_revisao_contadora_contingencia(contingencia, usuario, parecer):
    """
    Executa a revisão obrigatória da contadora e aplica a aprovação.

    Parecer e aplicação são atômicos: se a aplicação falhar, nada é gravado.
    Retorna (sucesso: bool, mensagem_erro: str | None).
    """
    from django.utils import timezone

    if not parecer:
        return False, "O parecer da contadora é obrigatório para concluir a revisão."

    try:
        with transaction.atomic():
            atual = type(contingencia).objects.select_for_update().get(pk=contingencia.pk)
            if atual.status != "PENDENTE_CONTADOR":
                raise _FalhaAplicacaoContingencia(
                    "A revisão contábil só pode ser feita quando a contingência estiver pendente da contadora."
                )
            contingencia.parecer_contadora = parecer
            contingencia.revisado_por_contadora = usuario
            contingencia.data_revisao_contadora = timezone.now()
            contingencia.save(update_fields=[
                "parecer_contadora", "revisado_por_contadora", "data_revisao_contadora"
            ])
            _aplicar_dados_contingencia(contingencia)
    except _FalhaAplicacaoContingencia as falha:
        _descartar_alteracoes_em_memoria(contingencia)
        return False, falha.mensagem

    return True, None


__all__ = [
    "PREFIXO_VALOR_A_RECEBER",
    "_CAMPOS_PERMITIDOS_CONTINGENCIA",
    "_STATUS_CONTINGENCIA_FINAL",
    "abrir_contingencia",
    "aplicar_aprovacao_contingencia",
    "determinar_requisitos_contingencia",
    "normalizar_dados_propostos_contingencia",
    "processar_aprovacao_contingencia",
    "processar_revisao_contadora_contingencia",
    "proximo_status_contingencia",
    "serializar_dados_propostos_contingencia",
    "sincronizar_flag_contingencia_processo",
]
