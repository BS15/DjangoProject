"""Validadores de domínio para suprimentos de fundos."""

from django.core.exceptions import ValidationError


def validar_regras_suprimento(cleaned_data):
    """Valida regras de negócio do formulário de suprimento de fundos.

    Retorna um dicionário no formato ``{campo: ValidationError}``.
    """
    errors = {}

    inicio_periodo = cleaned_data.get('inicio_periodo')
    fim_periodo = cleaned_data.get('fim_periodo')

    if inicio_periodo and fim_periodo and fim_periodo < inicio_periodo:
        errors['fim_periodo'] = ValidationError(
            "O período final não pode ser anterior ao período inicial."
        )

    return errors


def avisos_da_concessao(cleaned_data, hoje=None) -> list[str]:
    """Avisos da concessão (não bloqueiam): teto, suprimentos abertos do suprido, prazo de aplicação e
    suprido com prestação pendente. Cada um só vale se ligado na configuração da instalação."""
    from decimal import Decimal, InvalidOperation

    from django.conf import settings
    from django.utils import timezone

    from apps.suprimentos.models import PrestacaoContasSuprimento, SuprimentoDeFundos

    def _numero(nome, tipo):
        try:
            valor = getattr(settings, nome, "") or ""
            return tipo(str(valor)) if str(valor).strip() else None
        except (InvalidOperation, ValueError):
            return None

    hoje = hoje or timezone.localdate()
    avisos = []
    suprido = cleaned_data.get("suprido")
    valor = cleaned_data.get("valor_liquido")
    inicio, fim = cleaned_data.get("inicio_periodo"), cleaned_data.get("fim_periodo")

    teto = _numero("SUPRIMENTOS_LIMITE_POR_CONCESSAO", Decimal)
    if teto and valor is not None and valor > teto:
        teto_fmt = f"{teto:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
        avisos.append(f"Valor acima do teto por concessão (R$ {teto_fmt}).")

    prazo = _numero("SUPRIMENTOS_PRAZO_MAXIMO_APLICACAO_DIAS", int)
    if prazo and inicio and fim and (fim - inicio).days > prazo:
        avisos.append(f"Período de aplicação de {(fim - inicio).days} dias, acima do máximo de {prazo} dias.")

    if suprido is not None:
        abertos = SuprimentoDeFundos.objects.filter(suprido=suprido, estado="aberto")
        maximo = _numero("SUPRIMENTOS_MAXIMO_ABERTOS_POR_SUPRIDO", int)
        if maximo and abertos.count() >= maximo:
            avisos.append(f"O suprido já é responsável por {abertos.count()} suprimento(s) em aberto "
                          f"(máximo de {maximo}).")
        if getattr(settings, "SUPRIMENTOS_AVISA_SUPRIDO_PENDENTE", False):
            for s in abertos:
                prestacao = PrestacaoContasSuprimento.objects.filter(suprimento=s).first()
                devolvida = prestacao is not None and prestacao.estado == "aberta" and prestacao.motivo_devolucao
                atrasada = (prestacao is None or prestacao.submetido_em is None) and s.fim_periodo < hoje
                if devolvida:
                    avisos.append(f"O suprido tem a prestação do suprimento #{s.pk} em diligência "
                                  "(devolvida para correção).")
                elif atrasada:
                    avisos.append(f"O suprido tem a prestação do suprimento #{s.pk} pendente: a aplicação "
                                  f"terminou em {s.fim_periodo:%d/%m/%Y}.")
    return avisos


__all__ = ["avisos_da_concessao", "validar_regras_suprimento"]
