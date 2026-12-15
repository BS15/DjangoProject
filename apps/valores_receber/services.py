"""Serviços canônicos dos valores a receber.

Toda criação e mudança passa por aqui: os fluxos de origem (suprimento, diária, cancelamento,
retenções) e as telas usam as mesmas funções. As mudanças de estado são transições do motor
(``workflows/valor_a_receber.yaml``), chamadas pela ação.

Segregação: o devedor (credor vinculado ao usuário) nunca age sobre o próprio valor a receber.
"""

from __future__ import annotations

import logging
from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from apps.valores_receber import fluxo
from apps.valores_receber.models import ValorAReceber
from commons.workflow.avisos import registrar_avisos
from commons.workflow.excecoes import TransicaoBloqueada

logger = logging.getLogger(__name__)


def _transicionar(obj, acao, user, **kwargs):
    try:
        return obj.transicionar(acao, user, **kwargs)
    except TransicaoBloqueada as exc:
        raise ValidationError(exc.erros) from exc


def eh_o_devedor(user, valor: ValorAReceber) -> bool:
    devedor = valor.devedor
    return bool(user and devedor and devedor.usuario_id and devedor.usuario_id == getattr(user, "pk", None))


def _exigir_segregacao(user, valor):
    if eh_o_devedor(user, valor):
        raise PermissionDenied("O devedor não pode registrar nem decidir o próprio valor a receber.")


# ---------------------------------------------------------------------------------------- criação
def criar_valor_a_receber(*, processo, motivo, valor, descricao, usuario=None, natureza=None, tipo_devedor=None,
                          devedor=None, diaria=None, suprimento=None, data_limite=None, chave_origem="",
                          automatico=False) -> ValorAReceber:
    """Cria o valor a receber no estado de entrada da natureza.

    * Irregularidade nasce no estado inicial (EM APURAÇÃO): precisa de contraditório antes da cobrança.
    * Acerto regular nasce no estado de entrada de cobrança (A RECEBER).

    ``natureza`` vazia usa o padrão do motivo. ``tipo_devedor`` vazio é inferido: servidor quando o
    devedor é PF vinculado a usuário, diária ou suprimento; credor nos demais casos.
    """
    natureza = natureza or ValorAReceber.NATUREZA_PADRAO_POR_MOTIVO.get(motivo, ValorAReceber.IRREGULARIDADE)
    if not tipo_devedor:
        servidor = bool(diaria or suprimento or (devedor and devedor.usuario_id))
        tipo_devedor = ValorAReceber.DEVEDOR_SERVIDOR if servidor else ValorAReceber.DEVEDOR_CREDOR
    obj = ValorAReceber(
        processo_origem=processo, motivo=motivo, valor=Decimal(valor), descricao=(descricao or "").strip(),
        natureza=natureza, tipo_devedor=tipo_devedor, devedor=devedor, diaria=diaria, suprimento=suprimento,
        data_limite=data_limite, chave_origem=chave_origem, gerado_automaticamente=automatico,
        criado_por=usuario if getattr(usuario, "pk", None) else None,
    )
    if not obj.descricao:
        raise ValidationError({"descricao": "Descreva o que aconteceu e como o valor foi apurado."})
    if natureza == ValorAReceber.ACERTO_REGULAR and devedor is None:
        raise ValidationError({"devedor": "Informe quem devolve: o acerto regular já nasce em cobrança."})
    if usuario is not None and not automatico:
        _exigir_segregacao(usuario, obj)
    obj.full_clean(exclude=["estado", "workflow_versao"])
    estado = None if natureza == ValorAReceber.IRREGULARIDADE else fluxo.estado_de_entrada_cobranca()
    with transaction.atomic():
        obj.iniciar_fluxo(usuario, estado=estado)
        # Processo já registrado no sistema de processos: o achado vira documento complementar lá.
        from apps.pagamentos.integracao_sistema_processos import achado_posterior

        achado_posterior(processo, titulo=f"Valor a receber: {obj.get_motivo_display()}",
                         texto=f"R$ {obj.valor} — {obj.descricao}", usuario=usuario)
    logger.info("mutation=criar_valor_a_receber id=%s processo_id=%s motivo=%s natureza=%s valor=%s user_id=%s",
                obj.pk, processo.pk, motivo, natureza, valor, getattr(usuario, "pk", None))
    return obj


def registrar_valor_ja_recebido(*, processo, motivo, valor, descricao, comprovante, data, usuario, devedor,
                                diaria=None, suprimento=None, natureza=None, forma=None, chave_origem="",
                                automatico=True) -> ValorAReceber:
    """Valor que o fluxo de origem já recebeu com comprovante (saldo de suprimento, cancelamento pago):
    nasce A RECEBER e é quitado na mesma transação, para constar da lista única com a trilha completa.

    Irregularidade aqui só quando o contraditório aconteceu no fluxo de origem (ex.: glosa na revisão
    da prestação, com devolução para correção): o registro entra direto em cobrança.
    """
    from apps.pagamentos.models import DevolucaoProcessual

    with transaction.atomic():
        obj = ValorAReceber(
            processo_origem=processo, motivo=motivo, valor=Decimal(valor), descricao=descricao,
            natureza=natureza or ValorAReceber.ACERTO_REGULAR, devedor=devedor, diaria=diaria,
            suprimento=suprimento, chave_origem=chave_origem, gerado_automaticamente=automatico,
            tipo_devedor=(ValorAReceber.DEVEDOR_SERVIDOR if (diaria or suprimento or (devedor and devedor.usuario_id))
                          else ValorAReceber.DEVEDOR_CREDOR),
            criado_por=usuario if getattr(usuario, "pk", None) else None,
        )
        obj.full_clean(exclude=["estado", "workflow_versao"])
        obj.iniciar_fluxo(usuario, estado=fluxo.estado_de_entrada_cobranca())
        registrar_recebimento(
            obj, valor=valor, data=data, comprovante=comprovante, usuario=usuario,
            forma=forma or DevolucaoProcessual.FORMA_DEPOSITO, observacao=descricao, automatico=automatico,
        )
    return obj


# ---------------------------------------------------------------------------------- edição/apuração
CAMPOS_EDITAVEIS = ("tipo_devedor", "devedor", "valor", "descricao", "motivo", "data_limite")


def atualizar_apuracao(valor: ValorAReceber, dados: dict, usuario) -> ValorAReceber:
    """Corrige os dados enquanto o registro está em apuração (etiqueta ``editavel``)."""
    _exigir_segregacao(usuario, valor)
    if not fluxo.tem_etiqueta(valor, fluxo.EDITAVEL):
        raise ValidationError("Os dados só podem ser corrigidos durante a apuração.")
    for campo in CAMPOS_EDITAVEIS:
        if campo in dados:
            setattr(valor, campo, dados[campo])
    _exigir_segregacao(usuario, valor)  # o devedor pode ter mudado
    valor.full_clean(exclude=["estado", "workflow_versao"])
    valor.save()
    return valor


def notificar(valor: ValorAReceber, *, notificacao, notificado_em, prazo_defesa, usuario):
    """Anexa a notificação e abre o prazo de defesa (ação ``notificar``)."""
    _exigir_segregacao(usuario, valor)
    with transaction.atomic():
        valor.notificacao = notificacao
        valor.notificado_em = notificado_em
        valor.prazo_defesa = prazo_defesa
        erros = _verificar(valor, fluxo.ACAO_NOTIFICAR, usuario)
        if erros:
            raise ValidationError(erros)
        valor.save(update_fields=["notificacao", "notificado_em", "prazo_defesa"])
        return _transicionar(valor, fluxo.ACAO_NOTIFICAR, usuario)


def registrar_defesa(valor: ValorAReceber, *, defesa, recebida_em, usuario):
    """Junta a defesa apresentada pelo devedor (ação ``registrar_defesa``)."""
    _exigir_segregacao(usuario, valor)
    with transaction.atomic():
        valor.defesa = defesa
        valor.defesa_recebida_em = recebida_em
        erros = _verificar(valor, fluxo.ACAO_REGISTRAR_DEFESA, usuario)
        if erros:
            raise ValidationError(erros)
        valor.save(update_fields=["defesa", "defesa_recebida_em"])
        return _transicionar(valor, fluxo.ACAO_REGISTRAR_DEFESA, usuario)


def dispensar_contraditorio(valor: ValorAReceber, *, justificativa: str, ciente: bool, usuario):
    """Cobra a irregularidade sem notificação/defesa: decisão consciente, com justificativa na trilha.

    Ex.: o devedor já reconheceu e quer devolver; valor ínfimo; credor que devolve espontaneamente.
    Bloqueado só se a instalação tornar o contraditório obrigatório.
    """
    _exigir_segregacao(usuario, valor)
    justificativa = (justificativa or "").strip()
    if not ciente:
        raise ValidationError("Confirme que está ciente de que a cobrança seguirá sem notificação e defesa.")
    if not justificativa:
        raise ValidationError("Justifique a cobrança sem contraditório.")
    valor = _transicionar(valor, fluxo.ACAO_DISPENSAR_CONTRADITORIO, usuario, justificativa=justificativa)
    aviso = {"codigo": "contraditorio_dispensado",
             "mensagem": f"Cobrança sem notificação e defesa. Justificativa: {justificativa}"}
    registrar_avisos(valor, [aviso], usuario, contexto="dispensar contraditório")
    if valor.processo_origem_id:
        registrar_avisos(valor.processo_origem, [aviso], usuario, contexto=f"valor a receber #{valor.pk}")
    logger.info("mutation=dispensar_contraditorio valor_a_receber_id=%s user_id=%s", valor.pk, usuario.pk)
    return valor


def decidir_defesa(valor: ValorAReceber, *, acolher: bool, fundamentacao: str, usuario):
    """Ordenador decide: acolhe (cancela) ou rejeita/prazo vencido (libera a cobrança)."""
    _exigir_segregacao(usuario, valor)
    fundamentacao = (fundamentacao or "").strip()
    if not fundamentacao:
        raise ValidationError("Fundamente a decisão.")
    acao = fluxo.ACAO_ACOLHER_DEFESA if acolher else fluxo.ACAO_REJEITAR_DEFESA
    with transaction.atomic():
        valor = _transicionar(valor, acao, usuario, justificativa=fundamentacao)
        valor.decisao = fundamentacao
        valor.decidido_por = usuario
        valor.decidido_em = timezone.now()
        valor.save(update_fields=["decisao", "decidido_por", "decidido_em"])
    logger.info("mutation=decidir_defesa_valor_a_receber id=%s acolhida=%s user_id=%s", valor.pk, acolher, usuario.pk)
    return valor


def cancelar(valor: ValorAReceber, *, justificativa: str, usuario):
    """Cancela (registrado por engano ou valor não devido); só sem recebimentos (ação ``cancelar``)."""
    _exigir_segregacao(usuario, valor)
    justificativa = (justificativa or "").strip()
    with transaction.atomic():
        valor = _transicionar(valor, fluxo.ACAO_CANCELAR, usuario, justificativa=justificativa)
        valor.justificativa_cancelamento = justificativa
        valor.save(update_fields=["justificativa_cancelamento"])
    return valor


def anexar_autorizacao_desconto(valor: ValorAReceber, *, arquivo, usuario):
    """Termo em que o servidor autoriza o desconto em folha (CLT art. 462)."""
    _exigir_segregacao(usuario, valor)
    if valor.tipo_devedor != ValorAReceber.DEVEDOR_SERVIDOR:
        raise ValidationError("Desconto em folha só se aplica a servidor.")
    if not arquivo:
        raise ValidationError("Anexe o termo de autorização assinado pelo servidor.")
    valor.autorizacao_desconto = arquivo
    valor.save(update_fields=["autorizacao_desconto"])
    return valor


# ------------------------------------------------------------------------------------- recebimento
def registrar_recebimento(valor_a_receber: ValorAReceber, *, valor, data, comprovante, usuario=None,
                          forma=None, processo_compensacao=None, observacao="", automatico=False):
    """Registra um recebimento (parcial ou total). Quando a soma cobre o valor, quita (``quitar``).

    * Só com o registro em cobrança (etiqueta ``aceita_recebimento``): irregularidade passa antes
      pelo contraditório.
    * Desconto em folha: só servidor, com a autorização anexada ao valor a receber.
    * Compensação: informa o processo de pagamento ao mesmo credor em que o valor foi abatido.
    """
    from apps.pagamentos.models import DevolucaoProcessual

    obj = valor_a_receber
    if usuario is not None and not automatico:
        _exigir_segregacao(usuario, obj)
    forma = forma or DevolucaoProcessual.FORMA_DEPOSITO
    valor = Decimal(str(valor))
    erros = []
    if not fluxo.tem_etiqueta(obj, fluxo.ACEITA_RECEBIMENTO):
        erros.append(f"O valor está em \"{obj.rotulo_estado}\": recebimentos só depois de liberada a cobrança.")
    if valor <= 0:
        erros.append("Informe o valor recebido.")
    elif valor > obj.saldo_a_receber:
        erros.append(f"O recebimento (R$ {valor}) passa do saldo a receber (R$ {obj.saldo_a_receber}).")
    if not comprovante:
        erros.append("Anexe o comprovante do recebimento.")
    if not data:
        erros.append("Informe a data do recebimento.")
    if forma == DevolucaoProcessual.FORMA_DESCONTO_FOLHA:
        if obj.tipo_devedor != ValorAReceber.DEVEDOR_SERVIDOR:
            erros.append("Desconto em folha só se aplica a servidor.")
        elif not (obj.autorizacao_desconto and obj.autorizacao_desconto.name):
            erros.append("Desconto em folha exige a autorização escrita do servidor (CLT art. 462) anexada antes.")
    if forma == DevolucaoProcessual.FORMA_COMPENSACAO:
        if processo_compensacao is None:
            erros.append("Informe o processo de pagamento em que o valor foi compensado.")
        elif obj.devedor_id and processo_compensacao.credor_id != obj.devedor_id:
            erros.append("A compensação só vale em pagamento ao próprio devedor.")
    if erros:
        raise ValidationError(erros)

    with transaction.atomic():
        recebimento = DevolucaoProcessual(
            valor_a_receber=obj, processo=obj.processo_origem, valor_devolvido=valor, data_devolucao=data,
            forma=forma, processo_compensacao=processo_compensacao, comprovante=comprovante,
            motivo=(observacao or "").strip() or f"{obj.rotulo_relatorio}: {obj.get_motivo_display()}",
            registrado_por=usuario if getattr(usuario, "pk", None) else None,
        )
        recebimento.full_clean()
        recebimento.save()
        if obj.saldo_a_receber <= 0:
            obj.transicionar(fluxo.ACAO_QUITAR, usuario, automatica=True)
    logger.info("mutation=registrar_recebimento valor_a_receber_id=%s recebimento_id=%s valor=%s forma=%s user_id=%s",
                obj.pk, recebimento.pk, valor, forma, getattr(usuario, "pk", None))
    return recebimento


# ------------------------------------------------------------------------------------- contingência
CAMPOS_AJUSTAVEIS_POR_CONTINGENCIA = ("valor", "devedor_id", "tipo_devedor", "natureza", "motivo", "descricao",
                                     "data_limite")


def aplicar_ajuste_por_contingencia(valor_a_receber: ValorAReceber, ajuste: dict, contingencia):
    """Aplica o ajuste aprovado na contingência (válvula de escape fora do fluxo, com trilha e aprovações).

    Só barra o que deixaria os números incoerentes: valor abaixo do já recebido, ou ajuste de valor em
    registro encerrado (quitado ou cancelado: a diferença vira um novo valor a receber). Se o novo valor
    fica igual ao recebido, quita.
    """
    obj = ValorAReceber.objects.select_for_update().get(pk=valor_a_receber.pk)
    campos = []
    for campo, novo in ajuste.items():
        if campo not in CAMPOS_AJUSTAVEIS_POR_CONTINGENCIA:
            continue
        setattr(obj, campo, Decimal(str(novo)) if campo == "valor" else novo)
        campos.append(campo)
    if not campos:
        raise ValidationError("Nenhum campo do valor a receber para ajustar.")
    if "valor" in campos:
        if fluxo.estado_final(obj):
            raise ValidationError(
                f"Valor a receber em \"{obj.rotulo_estado}\": o valor não muda. Registre a diferença como novo valor a receber."
            )
        if obj.valor < obj.total_recebido:
            raise ValidationError(
                f"O novo valor (R$ {obj.valor}) fica abaixo do que já foi recebido (R$ {obj.total_recebido})."
            )
    obj.full_clean(exclude=["estado", "workflow_versao"])
    obj._history_user = contingencia.solicitante
    obj.save(update_fields=list(campos))
    usuario = contingencia.solicitante
    nota = f"Ajuste pela contingência #{contingencia.pk}."
    if "valor" in campos and obj.saldo_a_receber <= 0 and fluxo.acao_disponivel(obj, fluxo.ACAO_QUITAR):
        obj.transicionar(fluxo.ACAO_QUITAR, usuario, justificativa=nota, automatica=True)
    logger.info("mutation=ajuste_valor_a_receber_por_contingencia id=%s contingencia_id=%s campos=%s",
                obj.pk, contingencia.pk, ",".join(campos))
    return obj


def abrir_contingencia_de_ajuste(valor_a_receber: ValorAReceber, *, ajuste: dict, justificativa: str, usuario):
    """Abre a contingência que ajusta o valor a receber (sobre o processo de origem, mesma cadeia dele).

    Retorna ``(contingencia, cadeia)``: a cadeia são os rótulos das aprovações exigidas.
    """
    from apps.pagamentos import contingencias
    from apps.pagamentos.views.helpers.contingencias import PREFIXO_VALOR_A_RECEBER

    _exigir_segregacao(usuario, valor_a_receber)
    dados = {f"{PREFIXO_VALOR_A_RECEBER}{c}": v for c, v in ajuste.items()
             if c in CAMPOS_AJUSTAVEIS_POR_CONTINGENCIA and v not in (None, "")}
    if not dados:
        raise ValidationError("Informe ao menos um campo a ajustar.")
    contingencia = contingencias.abrir(alvo=valor_a_receber.processo_origem, usuario=usuario,
                                       justificativa=justificativa, dados_propostos=dados,
                                       valor_a_receber=valor_a_receber)
    return contingencia, contingencias.cadeia(contingencia)


def _verificar(obj, acao, usuario):
    from commons.workflow.api import get_workflow

    try:
        return get_workflow(obj).verificar(obj, acao, usuario)
    except TransicaoBloqueada as exc:
        return exc.erros


# ------------------------------------------------------------------- encargos de atraso (retenções)
def registrar_encargos_de_atraso(*, processo, valor, chave_origem, descricao, usuario=None):
    """Multa e juros pagos por atraso: irregularidade em apuração, responsável a designar.

    Idempotente pela ``chave_origem``: guia substituída atualiza o valor enquanto em apuração; valor
    zero (guia sem encargos) cancela o registro ainda não cobrado.
    """
    valor = Decimal(str(valor or 0))
    existente = ValorAReceber.objects.filter(chave_origem=chave_origem).order_by("-pk").first()
    if existente is not None and fluxo.estado_final(existente):
        existente = None
    if existente is None:
        if valor <= 0:
            return None
        return criar_valor_a_receber(
            processo=processo, motivo=ValorAReceber.MOTIVO_MULTA_JUROS_ATRASO, valor=valor, descricao=descricao,
            usuario=usuario, natureza=ValorAReceber.IRREGULARIDADE, tipo_devedor=ValorAReceber.DEVEDOR_SERVIDOR,
            chave_origem=chave_origem, automatico=True,
        )
    if not fluxo.tem_etiqueta(existente, fluxo.EDITAVEL):
        logger.warning("encargos_de_atraso: valor a receber #%s já em contraditório/cobrança; guia nova ignorada",
                       existente.pk)
        return existente
    if valor <= 0:
        motivo = "Guia substituída por outra sem multa e juros."
        with transaction.atomic():
            existente.transicionar(fluxo.ACAO_DESCARTAR, usuario, justificativa=motivo, automatica=True)
            existente.justificativa_cancelamento = motivo
            existente.save(update_fields=["justificativa_cancelamento"])
        return existente
    existente.valor = valor
    existente.descricao = descricao
    existente.save(update_fields=["valor", "descricao"])
    return existente
