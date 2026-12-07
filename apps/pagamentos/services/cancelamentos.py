"""Serviços canônicos para cancelamento de processos, verbas e suprimentos."""

from django.core.exceptions import ValidationError
from django.db import transaction

from apps.pagamentos.domain_models import (
    ESTADOS_PROCESSO_PAGOS_E_POSTERIORES,
    CancelamentoProcessual,
    DevolucaoProcessual,
    EstadoProcesso,
)
from commons.shared.views import (  # noqa: F401  (reexportado: extrator único, BUG-020)
    extrair_dados_devolucao_do_post,
)


def _status_processo(processo) -> str:
    """Código do estado do processo (``EstadoProcesso``), ou string vazia."""
    return processo.estado if processo else ""


def _processo_pago_ou_posterior(processo) -> bool:
    """Retorna True quando o processo está em estágio pago ou posterior."""
    return _status_processo(processo) in ESTADOS_PROCESSO_PAGOS_E_POSTERIORES


def _set_processo_cancelado(processo, usuario, justificativa, *, transicao="cancelar"):
    """Cancela o processo pelo motor (``cancelar`` ou, vindo de verba/suprimento, ``cancelar_por_vinculo``)."""
    processo.transicionar(transicao, usuario, justificativa=justificativa.strip())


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
    if status == EstadoProcesso.ARQUIVADO:
        raise ValidationError(f"Processo #{processo.pk} está arquivado e não pode ser cancelado.")
    if status == EstadoProcesso.CANCELADO_ANULADO:
        raise ValidationError(f"Processo #{processo.pk} já está cancelado.")


def registrar_cancelamento_processo(processo, justificativa: str, usuario, dados_devolucao: dict | None = None):
    """Cancela processo e registra devolução quando o processo já foi pago."""
    _validar_justificativa(justificativa)
    _validar_processo_cancelavel(processo)
    processo_pago = _processo_pago_ou_posterior(processo)
    _validar_dados_devolucao(dados_devolucao, processo_pago, "Processo")

    with transaction.atomic():
        # Revalida sob lock: duas submissões simultâneas não podem gerar dois cancelamentos.
        processo = type(processo).objects.select_for_update().get(pk=processo.pk)
        _validar_processo_cancelavel(processo)
        if _processo_pago_ou_posterior(processo) != processo_pago:
            raise ValidationError("O status do processo mudou durante o cancelamento. Tente novamente.")
        if processo_pago and dados_devolucao:
            _criar_devolucao(
                processo,
                dados_devolucao,
                motivo_padrao=f"Devolução referente ao cancelamento do Processo #{processo.pk}.",
            )
        _set_processo_cancelado(processo, usuario, justificativa)
        CancelamentoProcessual.objects.create(
            processo=processo,
            tipo=CancelamentoProcessual.TIPO_PROCESSO,
            justificativa=justificativa.strip(),
            registrado_por=usuario,
        )


def verba_esta_paga(verba) -> bool:
    """Verba paga = marcada como PAGA ou contida em processo já baixado (pago ou posterior)."""
    from apps.verbas_indenizatorias.constants import EstadoVerba

    processo = getattr(verba, "processo", None)
    return verba.estado == EstadoVerba.PAGA or (processo is not None and _processo_pago_ou_posterior(processo))


def _tipo_e_campo_cancelamento(verba):
    """Retorna (tipo de CancelamentoProcessual, nome do FK) para a verba."""
    from apps.verbas_indenizatorias.models import (
        AuxilioRepresentacao,
        Diaria,
        Jeton,
        ReembolsoCombustivel,
    )

    mapa = (
        (Diaria, CancelamentoProcessual.TIPO_DIARIA, "diaria"),
        (ReembolsoCombustivel, CancelamentoProcessual.TIPO_REEMBOLSO, "reembolso"),
        (Jeton, CancelamentoProcessual.TIPO_JETON, "jeton"),
        (AuxilioRepresentacao, CancelamentoProcessual.TIPO_AUXILIO, "auxilio"),
    )
    for modelo, tipo, campo in mapa:
        if isinstance(verba, modelo):
            return tipo, campo
    raise ValidationError("Tipo de verba não suportado para cancelamento.")


def _validar_status_cancelavel(verba):
    """Recusa verba cujo estado não admite a transição ``cancelar`` (cancelada ou rejeitada)."""
    from apps.verbas_indenizatorias.constants import EstadoVerba
    from commons.workflow.api import get_workflow

    if verba.estado == EstadoVerba.CANCELADO:
        raise ValidationError("A verba já está cancelada.")
    if verba.estado == EstadoVerba.REJEITADA:
        raise ValidationError("Verba rejeitada não pode ser cancelada.")
    if not get_workflow(verba).definicao.transicoes["cancelar"].parte_de(verba.estado):
        raise ValidationError(f"Verba em {verba.rotulo_estado} não pode ser cancelada.")


def _definir_status_cancelado(verba, usuario, justificativa, *, autorizada=None):
    """Cancela a verba pelo motor; sem pagamento, ``autorizada`` volta a falso."""
    verba.transicionar("cancelar", usuario, justificativa=justificativa)
    if autorizada is not None and hasattr(verba, "autorizada") and verba.autorizada != autorizada:
        verba.autorizada = autorizada
        verba.save(update_fields=["autorizada"])


def _validar_diaria_sem_reembolso_ativo(verba):
    """Diária com reembolso de combustível ativo não é cancelada: o reembolso é cancelado antes."""
    from apps.verbas_indenizatorias.models import ESTADOS_REEMBOLSO_INATIVOS, Diaria

    if not isinstance(verba, Diaria):
        return
    ativo = verba.reembolsos_combustivel.exclude(estado__in=ESTADOS_REEMBOLSO_INATIVOS).first()
    if ativo:
        raise ValidationError(
            f"A diária tem o reembolso de combustível #{ativo.pk} ({ativo.rotulo_estado}). "
            "Cancele o reembolso antes de cancelar a diária."
        )


def _processo_sem_itens_de_verba(processo) -> bool:
    """True quando nenhuma verba (de qualquer tipo) continua vinculada ao processo."""
    return not (
        processo.diarias.exists()
        or processo.reembolsos_combustivel.exists()
        or processo.jetons.exists()
        or processo.auxilios_representacao.exists()
    )


def cancelar_verba(verba, justificativa: str, usuario, dados_devolucao: dict | None = None):
    """Cancela uma verba indenizatória sem anular o processo que a agrupa (docs/fluxos/cancelamento.md §2).

    - Sem processo: só a verba é cancelada.
    - Em processo ainda **não autorizado** e não pago: a verba é desvinculada e os totais do
      processo recalculados. O processo só é cancelado se ficar sem nenhuma verba.
    - Em processo **autorizado e ainda não pago**: recusado — a verba não pode sair do processo
      nessa etapa.
    - **Paga**: a verba permanece no processo (o total mantém o valor debitado), a devolução é
      obrigatória e registrada no processo, e o processo segue seu fluxo.

    Com processo, o ``CancelamentoProcessual`` aponta para ele, para constar no histórico do processo.
    """
    from apps.verbas_indenizatorias.services.vinculos_diaria import (
        processo_em_pre_autorizacao,
        recalcular_totais_processo_verbas,
    )

    _validar_justificativa(justificativa)
    tipo_cancelamento, campo_verba = _tipo_e_campo_cancelamento(verba)

    _validar_status_cancelavel(verba)
    _validar_diaria_sem_reembolso_ativo(verba)

    processo = getattr(verba, "processo", None)
    verba_paga = verba_esta_paga(verba)
    if verba_paga and not processo:
        raise ValidationError("Verba paga sem processo vinculado não pode ser cancelada: a devolução exige o processo.")
    if processo and not verba_paga and not processo_em_pre_autorizacao(processo):
        raise ValidationError(
            f"O processo #{processo.pk} já foi autorizado e ainda não foi pago: a verba não pode ser "
            "desvinculada nem cancelada nesta etapa. Cancele após o pagamento, registrando a devolução."
        )
    _validar_dados_devolucao(dados_devolucao, verba_paga, "Verba indenizatória")

    identificador = getattr(verba, "numero_siscac", None) or getattr(verba, "numero_sequencial", None) or verba.pk
    with transaction.atomic():
        if verba_paga:
            _criar_devolucao(
                processo,
                dados_devolucao,
                motivo_padrao=f"Devolução referente ao cancelamento da verba {identificador} após o pagamento.",
            )
            # Vínculo e ``autorizada`` são preservados: o pagamento aconteceu e segue no total do processo.
            _definir_status_cancelado(verba, usuario, justificativa)
        else:
            if processo:
                verba.processo = None
                verba.save(update_fields=["processo"])
                recalcular_totais_processo_verbas(processo)
                if _processo_sem_itens_de_verba(processo):
                    _set_processo_cancelado(processo, usuario, justificativa, transicao="cancelar_por_vinculo")
            _definir_status_cancelado(verba, usuario, justificativa, autorizada=False)

        CancelamentoProcessual.objects.create(
            processo=processo,
            tipo=tipo_cancelamento,
            justificativa=justificativa.strip(),
            registrado_por=usuario,
            **{campo_verba: verba},
        )


def cancelar_suprimento(suprimento, justificativa: str, usuario, dados_devolucao: dict | None = None):
    """Cancela suprimento de fundos e registra devolução se já estava encerrado."""
    from apps.suprimentos.models import StatusChoicesSuprimentoDeFundos

    _validar_justificativa(justificativa)
    processo = getattr(suprimento, "processo", None)
    if not processo:
        raise ValidationError("O suprimento precisa estar vinculado a um processo para ser cancelado.")

    status_suprimento = ((getattr(getattr(suprimento, "status", None), "status_choice", "") or "").upper())
    if status_suprimento == EstadoProcesso.CANCELADO_ANULADO.label:
        raise ValidationError(f"Suprimento #{suprimento.pk} já está cancelado.")
    # O numerário sai do erário quando o processo é pago (crédito no cartão do suprido), antes da
    # prestação de contas: a partir daí, cancelar exige a devolução correspondente.
    suprimento_pago = status_suprimento == "ENCERRADO" or _processo_pago_ou_posterior(processo)
    _validar_dados_devolucao(dados_devolucao, suprimento_pago, "Suprimento de fundos")

    status_cancelado, _ = StatusChoicesSuprimentoDeFundos.objects.get_or_create(
        status_choice__iexact=EstadoProcesso.CANCELADO_ANULADO.label,
        defaults={"status_choice": EstadoProcesso.CANCELADO_ANULADO.label},
    )

    with transaction.atomic():
        if suprimento_pago and dados_devolucao:
            _criar_devolucao(
                processo,
                dados_devolucao,
                motivo_padrao=f"Devolução referente ao cancelamento do Suprimento #{suprimento.pk}.",
            )
        _set_processo_cancelado(processo, usuario, justificativa, transicao="cancelar_por_vinculo")
        suprimento.status = status_cancelado
        suprimento.save(update_fields=["status"])
        CancelamentoProcessual.objects.create(
            processo=processo,
            tipo=CancelamentoProcessual.TIPO_SUPRIMENTO,
            justificativa=justificativa.strip(),
            registrado_por=usuario,
            suprimento=suprimento,
        )
