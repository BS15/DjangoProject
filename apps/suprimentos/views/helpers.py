"""Funções auxiliares privadas do pagamentos de suprimentos."""

from collections.abc import Mapping
from datetime import datetime
from typing import Any

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import UploadedFile
from django.db import transaction

from apps.suprimentos.models import DespesaSuprimento, StatusChoicesSuprimentoDeFundos
from commons.shared.text_tools import parse_brl_decimal


def _suprimento_encerrado(suprimento: Any) -> bool:
    """Indica se o suprimento está fechado (encerrado ou cancelado) e não aceita mais lançamentos."""
    status = (suprimento.status.status_choice.upper() if suprimento.status else "")
    return status in {"ENCERRADO", "CANCELADO / ANULADO"}


def _e_suprido(user: Any, suprimento: Any) -> bool:
    """Indica se ``user`` é o usuário vinculado ao credor suprido do suprimento."""
    suprido = getattr(suprimento, "suprido", None)
    return bool(suprido and getattr(suprido, "usuario_id", None) and suprido.usuario_id == user.pk)


def _e_backoffice_suprimentos(user: Any) -> bool:
    """Backoffice de suprimentos: quem concede ou revisa prestações (controle_acesso_contextual.md §3.1)."""
    return user.has_perm("suprimentos.pode_gerenciar_concessao_suprimento") or user.has_perm(
        "suprimentos.pode_gerir_prestacao_contas_suprimento"
    )


def _pode_acessar_suprimento(user: Any, suprimento: Any) -> bool:
    """Lança despesas e envia a prestação: só o suprido, pelo vínculo credor.usuario.

    Sem permissão no decorator, como o beneficiário da diária (controle_acesso_contextual.md §3.1):
    o termo de fidedignidade é pessoal, e o backoffice não presta contas em nome do suprido.
    """
    return _e_suprido(user, suprimento)


def _ve_suprimentos_alheios(user: Any) -> bool:
    """Painel com todos os suprimentos (backoffice); os demais veem só os seus."""
    return user.has_perm("suprimentos.acesso_backoffice") or _e_backoffice_suprimentos(user)


def _prestacao_aberta(suprimento: Any) -> bool:
    """Despesas e envio só enquanto a prestação não foi enviada nem encerrada (suprimento_fundos.md §3)."""
    from apps.suprimentos.models import PrestacaoContasSuprimento

    prestacao = PrestacaoContasSuprimento.objects.filter(suprimento=suprimento).first()
    return prestacao is None or prestacao.status == PrestacaoContasSuprimento.STATUS_ABERTA


def _salvar_despesa_manual(
    suprimento: Any,
    dados_post: Mapping[str, str],
    arquivo_pdf: UploadedFile | None,
) -> DespesaSuprimento:
    """Valida os dados brutos do POST e persiste uma despesa."""
    data_raw = dados_post.get("data", "").strip()
    detalhamento = dados_post.get("detalhamento", "").strip()
    valor_raw = dados_post.get("valor", "").strip()

    if not (data_raw and detalhamento and valor_raw):
        raise ValidationError("Dados incompletos para registrar despesa.")

    try:
        data_obj = datetime.strptime(data_raw, "%Y-%m-%d").date()  # noqa: DTZ007 — data sem horário, fuso irrelevante
    except ValueError as exc:
        raise ValidationError("Data da despesa inválida.") from exc

    valor = parse_brl_decimal(valor_raw)
    if valor is None:
        raise ValidationError("Valor da despesa inválido.")

    return DespesaSuprimento.objects.create(
        suprimento=suprimento,
        data=data_obj,
        estabelecimento=dados_post.get("estabelecimento"),
        detalhamento=detalhamento,
        nota_fiscal=dados_post.get("nota_fiscal"),
        valor=valor,
        arquivo=arquivo_pdf,
    )


def _atualizar_status_apos_fechamento(suprimento, usuario=None) -> None:
    """Encerra o suprimento depois da prestação aprovada.

    O processo vinculado já foi pago (crédito no cartão do suprido) antes da aplicação dos recursos;
    ele aguarda em "Pago - Em Conferência", e a guarda ``prestacao_suprimento_encerrada`` libera a
    conferência quando o suprimento fica ENCERRADO.
    """
    with transaction.atomic():
        status_encerrado, _ = StatusChoicesSuprimentoDeFundos.objects.get_or_create(status_choice="ENCERRADO")
        suprimento.status = status_encerrado
        suprimento.save(update_fields=["status"])
