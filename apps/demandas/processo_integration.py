"""Pontos de contato da caixa de entrada com o cadastro de processos (pagamentos).

A tela de novo processo chama estas funções quando é aberta a partir de uma demanda: a capa vem
preenchida com os dados da demanda e, ao salvar, a demanda é aceita na mesma transação (documentos
copiados na ordem organizada na triagem).
"""

from __future__ import annotations

from django.core.exceptions import ValidationError

from apps.demandas import services
from apps.demandas.models import Demanda


def demanda_para_cadastro(demanda_id, usuario):
    """Demanda que pode virar processo por este usuário, ou ``ValidationError`` explicando por que não."""
    try:
        demanda = Demanda.objects.select_related("credor").get(pk=int(demanda_id))
    except (Demanda.DoesNotExist, TypeError, ValueError) as exc:
        raise ValidationError("Demanda não encontrada.") from exc
    services.demanda_aceitavel(demanda, usuario)
    return demanda


def contexto_cadastro(demanda):
    """Valores iniciais da capa e avisos da triagem para a tela de novo processo."""
    return services.dados_capa_processo(demanda), services.avisos(demanda)


def aceitar_no_cadastro(demanda, processo, usuario, *, ciente: bool):
    """Aceita a demanda com o processo recém-criado (chamar dentro da transação da criação)."""
    return services.aceitar_criando_processo(demanda, processo, usuario, ciente=ciente)
