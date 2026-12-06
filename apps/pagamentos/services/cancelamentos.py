"""Serviços canônicos para cancelamento de processos, verbas e suprimentos."""

from django.core.exceptions import ValidationError
from django.db import transaction

from apps.pagamentos.domain_models import (
    STATUS_PROCESSO_PAGOS_E_POSTERIORES,
    CancelamentoProcessual,
    DevolucaoProcessual,
    StatusChoicesProcesso,
    StatusProcesso,
)
from commons.shared.views import (  # noqa: F401  (reexportado: extrator único, BUG-020)
    extrair_dados_devolucao_do_post,
)


def _status_processo(processo) -> str:
    """Retorna o status textual do processo em maiúsculas, ou string vazia."""
    if not processo or not processo.status:
        return ""
    return (processo.status.opcao_status or "").upper()


def _processo_pago_ou_posterior(processo) -> bool:
    """Retorna True quando o processo está em estágio pago ou posterior."""
    return _status_processo(processo) in STATUS_PROCESSO_PAGOS_E_POSTERIORES


def _set_processo_cancelado(processo):
    """Altera o status do processo para CANCELADO_ANULADO."""
    status_cancelado, _ = StatusChoicesProcesso.objects.get_or_create(
        opcao_status__iexact=StatusProcesso.CANCELADO_ANULADO,
        defaults={"opcao_status": StatusProcesso.CANCELADO_ANULADO},
    )
    processo.status = status_cancelado
    processo.save(update_fields=["status"])


def _validar_justificativa(justificativa: str):
    """Lança ValidationError se a justificativa estiver vazia."""
    if not (justificativa or "").strip():
        raise ValidationError("A justificativa do cancelamento é obrigatória.")


def _validar_dados_devolucao(dados_devolucao: dict | None, entidade_paga: bool, entidade_label: str):
    """Quando entidade está paga, exige dados de devolução completos."""
    if not entidade_paga:
        return
    if not dados_devolucao:
        raise ValidationError(
            f"{entidade_label} com status pago requer devolução correspondente ao cancelamento."
        )
    if not dados_devolucao.get("valor_devolvido"):
        raise ValidationError("Informe o valor da devolução.")
    if not dados_devolucao.get("data_devolucao"):
        raise ValidationError("Informe a data da devolução.")
    if not dados_devolucao.get("comprovante"):
        raise ValidationError("O comprovante da devolução é obrigatório.")


def _criar_devolucao(processo, dados_devolucao: dict, motivo_padrao: str):
    """Cria o registro de DevolucaoProcessual dentro de uma transação atômica já aberta."""
    motivo = (dados_devolucao.get("motivo") or "").strip() or motivo_padrao
    DevolucaoProcessual.objects.create(
        processo=processo,
        valor_devolvido=dados_devolucao["valor_devolvido"],
        data_devolucao=dados_devolucao["data_devolucao"],
        motivo=motivo,
        comprovante=dados_devolucao["comprovante"],
    )


def _validar_processo_cancelavel(processo):
    """pagamentos.md §3/§18: cancelamento só para processo não arquivado e ainda não cancelado."""
    status = _status_processo(processo)
    if status == StatusProcesso.ARQUIVADO:
        raise ValidationError(f"Processo #{processo.pk} está arquivado e não pode ser cancelado.")
    if status == StatusProcesso.CANCELADO_ANULADO:
        raise ValidationError(f"Processo #{processo.pk} já está cancelado.")


def registrar_cancelamento_processo(processo, justificativa: str, usuario, dados_devolucao: dict | None = None):
    """Cancela processo e registra devolução quando o processo já foi pago."""
    _validar_justificativa(justificativa)
    _validar_processo_cancelavel(processo)
    processo_pago = _processo_pago_ou_posterior(processo)
    _validar_dados_devolucao(dados_devolucao, processo_pago, "Processo")

    with transaction.atomic():
        # Revalida sob lock: duas submissões simultâneas não podem gerar dois cancelamentos.
        processo = type(processo).objects.select_for_update().select_related("status").get(pk=processo.pk)
        _validar_processo_cancelavel(processo)
        if _processo_pago_ou_posterior(processo) != processo_pago:
            raise ValidationError("O status do processo mudou durante o cancelamento. Tente novamente.")
        if processo_pago and dados_devolucao:
            _criar_devolucao(
                processo,
                dados_devolucao,
                motivo_padrao=f"Devolução referente ao cancelamento do Processo #{processo.pk}.",
            )
        _set_processo_cancelado(processo)
        CancelamentoProcessual.objects.create(
            processo=processo,
            tipo=CancelamentoProcessual.TIPO_PROCESSO,
            justificativa=justificativa.strip(),
            registrado_por=usuario,
        )


def _processo_sem_itens_de_verba(processo) -> bool:
    """True quando nenhuma verba (de qualquer tipo) continua vinculada ao processo."""
    return not (
        processo.diarias.exists()
        or processo.reembolsos_combustivel.exists()
        or processo.jetons.exists()
        or processo.auxilios_representacao.exists()
    )


def diaria_esta_paga(diaria) -> bool:
    """Diária paga = marcada como PAGA ou contida em processo já baixado (pago ou posterior)."""
    status = ((getattr(getattr(diaria, "status", None), "status_choice", "") or "").upper())
    processo = getattr(diaria, "processo", None)
    return status == "PAGA" or (processo is not None and _processo_pago_ou_posterior(processo))


def _cancelar_diaria(diaria, justificativa: str, usuario, dados_devolucao: dict | None = None):
    """Cancela uma diária sem anular o processo que a agrupa (docs/fluxos/diarias.md §9).

    - Não paga: a diária é desvinculada do processo, cujos totais são recalculados. O processo
      só é cancelado se ficar sem nenhuma verba.
    - Paga: a diária permanece no processo (o valor debitado continua compondo o total) e a
      devolução é registrada no processo. O processo segue seu fluxo normal.

    Em ambos os casos o ``CancelamentoProcessual`` aponta para o processo, para que o
    cancelamento apareça no histórico do processo.
    """
    from apps.verbas_indenizatorias.constants import STATUS_VERBA_CANCELADA
    from apps.verbas_indenizatorias.services.vinculos_diaria import (
        recalcular_totais_processo_verbas,
    )
    from apps.verbas_indenizatorias.validators import verificar_turnpike_diaria

    status_diaria = ((getattr(getattr(diaria, "status", None), "status_choice", "") or "").upper())
    if status_diaria == STATUS_VERBA_CANCELADA:
        raise ValidationError("A verba já está cancelada.")
    erros = verificar_turnpike_diaria(diaria, status_diaria, STATUS_VERBA_CANCELADA)
    if erros:
        raise ValidationError(erros)

    processo = diaria.processo
    diaria_paga = diaria_esta_paga(diaria)
    if diaria_paga and not processo:
        raise ValidationError("Verba paga sem processo vinculado não pode ser cancelada: a devolução exige o processo.")
    _validar_dados_devolucao(dados_devolucao, diaria_paga, "Diária")

    identificador = diaria.numero_siscac or diaria.pk
    with transaction.atomic():
        if diaria_paga:
            _criar_devolucao(
                processo,
                dados_devolucao,
                motivo_padrao=f"Devolução referente ao cancelamento da diária {identificador} após o pagamento.",
            )
            # Vínculo e ``autorizada`` são preservados: o pagamento aconteceu e segue no total do processo.
            diaria.avancar_status(STATUS_VERBA_CANCELADA)
        else:
            if processo:
                diaria.processo = None
                diaria.save(update_fields=["processo"])
                recalcular_totais_processo_verbas(processo)
                if _processo_sem_itens_de_verba(processo) and _status_processo(processo) not in (
                    StatusProcesso.CANCELADO_ANULADO,
                    StatusProcesso.ARQUIVADO,
                ):
                    _set_processo_cancelado(processo)
            diaria.avancar_status(STATUS_VERBA_CANCELADA, autorizada=False)

        CancelamentoProcessual.objects.create(
            processo=processo,
            tipo=CancelamentoProcessual.TIPO_DIARIA,
            justificativa=justificativa.strip(),
            registrado_por=usuario,
            diaria=diaria,
        )


def cancelar_verba(verba, justificativa: str, usuario, dados_devolucao: dict | None = None):
    """Cancela verba indenizatória e registra devolução se já estava paga."""
    from apps.verbas_indenizatorias.models import (
        AuxilioRepresentacao,
        Diaria,
        Jeton,
        ReembolsoCombustivel,
    )

    _validar_justificativa(justificativa)
    if isinstance(verba, Diaria):
        _cancelar_diaria(verba, justificativa, usuario, dados_devolucao)
        return
    processo = getattr(verba, "processo", None)
    if not processo and hasattr(verba, "diaria") and verba.diaria:
        processo = verba.diaria.processo

    status_verba = ((getattr(getattr(verba, "status", None), "status_choice", "") or "").upper())
    if status_verba == StatusProcesso.CANCELADO_ANULADO:
        raise ValidationError("A verba já está cancelada.")
    verba_paga = status_verba == "PAGA"
    if verba_paga and not processo:
        raise ValidationError("Verba paga sem processo vinculado não pode ser cancelada: a devolução exige o processo.")
    _validar_dados_devolucao(dados_devolucao, verba_paga, "Verba indenizatória")

    tipo_cancelamento = None
    kwargs_cancelamento = {}

    if isinstance(verba, ReembolsoCombustivel):
        tipo_cancelamento = CancelamentoProcessual.TIPO_REEMBOLSO
        kwargs_cancelamento["reembolso"] = verba
    elif isinstance(verba, Jeton):
        tipo_cancelamento = CancelamentoProcessual.TIPO_JETON
        kwargs_cancelamento["jeton"] = verba
    elif isinstance(verba, AuxilioRepresentacao):
        tipo_cancelamento = CancelamentoProcessual.TIPO_AUXILIO
        kwargs_cancelamento["auxilio"] = verba
    else:
        raise ValidationError("Tipo de verba não suportado para cancelamento.")

    with transaction.atomic():
        if verba_paga and dados_devolucao:
            _criar_devolucao(
                processo,
                dados_devolucao,
                motivo_padrao=f"Devolução referente ao cancelamento da verba #{verba.pk}.",
            )
        # diarias.md (diagrama): antes do vínculo (RASCUNHO/SOLICITADA/APROVADA) só a verba é cancelada.
        if processo:
            _set_processo_cancelado(processo)
        verba.definir_status(StatusProcesso.CANCELADO_ANULADO, autorizada=False)

        CancelamentoProcessual.objects.create(
            processo=processo,
            tipo=tipo_cancelamento,
            justificativa=justificativa.strip(),
            registrado_por=usuario,
            **kwargs_cancelamento,
        )


def cancelar_suprimento(suprimento, justificativa: str, usuario, dados_devolucao: dict | None = None):
    """Cancela suprimento de fundos e registra devolução se já estava encerrado."""
    from apps.suprimentos.models import StatusChoicesSuprimentoDeFundos

    _validar_justificativa(justificativa)
    processo = getattr(suprimento, "processo", None)
    if not processo:
        raise ValidationError("O suprimento precisa estar vinculado a um processo para ser cancelado.")

    status_suprimento = ((getattr(getattr(suprimento, "status", None), "status_choice", "") or "").upper())
    suprimento_pago = status_suprimento == "ENCERRADO"
    _validar_dados_devolucao(dados_devolucao, suprimento_pago, "Suprimento de fundos")

    status_cancelado, _ = StatusChoicesSuprimentoDeFundos.objects.get_or_create(
        status_choice__iexact=StatusProcesso.CANCELADO_ANULADO,
        defaults={"status_choice": StatusProcesso.CANCELADO_ANULADO},
    )

    with transaction.atomic():
        if suprimento_pago and dados_devolucao:
            _criar_devolucao(
                processo,
                dados_devolucao,
                motivo_padrao=f"Devolução referente ao cancelamento do Suprimento #{suprimento.pk}.",
            )
        _set_processo_cancelado(processo)
        suprimento.status = status_cancelado
        suprimento.save(update_fields=["status"])
        CancelamentoProcessual.objects.create(
            processo=processo,
            tipo=CancelamentoProcessual.TIPO_SUPRIMENTO,
            justificativa=justificativa.strip(),
            registrado_por=usuario,
            suprimento=suprimento,
        )
