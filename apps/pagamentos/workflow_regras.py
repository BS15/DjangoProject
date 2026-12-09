"""Blocos de domínio do workflow ``processo_pagamento`` (carregados por ``autodiscover_modules``).

As guardas reproduzem, bloco a bloco, as regras do antigo ``verificar_turnpike``: as mensagens são
as mesmas que o usuário já via. Quais guardas valem em cada transição está em
``workflows/processo_pagamento.yaml``; aqui só a regra.
"""

from __future__ import annotations

import io
import logging
from decimal import Decimal

from django.db.models import Q
from django.utils import timezone
from django.utils.dateparse import parse_date
from pypdf import PdfReader

from apps.pagamentos.fluxo import ACOES_USADAS, PROCESSO_PAGAMENTO, ROTAS_USADAS
from commons.shared.text_tools import format_brl_currency
from commons.workflow.registro import efeito, guarda, registrar_uso

logger = logging.getLogger(__name__)

# Ações e telas que apps/pagamentos usa: o system check avisa se a definição vigente não as tem.
registrar_uso(PROCESSO_PAGAMENTO, acoes=ACOES_USADAS, rotas=ROTAS_USADAS)


# ---------------------------------------------------------------------------- guardas
def _documento_legivel(processo, doc) -> bool:
    try:
        if not doc.arquivo or not doc.arquivo.name or not doc.arquivo.storage.exists(doc.arquivo.name):
            return False
        with doc.arquivo.open("rb") as arquivo:
            conteudo = arquivo.read()
        if not conteudo:
            return False
        if doc.arquivo.name.lower().endswith(".pdf"):
            try:
                return len(PdfReader(io.BytesIO(conteudo)).pages) > 0
            except Exception as exc:  # noqa: BLE001 — pypdf levanta tipos variados em PDF corrompido
                logger.warning("evento=erro_leitura_pdf_turnpike processo_id=%s documento_id=%s erro=%s",
                               getattr(processo, "id", None), getattr(doc, "id", None), exc)
                return False
        return True
    except (OSError, TypeError, ValueError) as exc:
        logger.warning(
            "evento=erro_validacao_material_documento_orcamentario processo_id=%s documento_id=%s erro=%s",
            getattr(processo, "id", None), getattr(doc, "id", None), exc,
        )
        return False


@guarda("documento_orcamentario_valido", "Documento orçamentário anexado, existente, legível e não vazio.")
def documento_orcamentario_valido(obj):
    processo = obj
    docs = processo.documentos.filter(tipo__tipo_documento__iexact="DOCUMENTOS ORÇAMENTÁRIOS")
    if not docs.exists():
        return [(
            'Para avançar para "Aguardando Liquidação" é necessário anexar ao menos '
            'um documento do tipo "DOCUMENTOS ORÇAMENTÁRIOS".'
        )]
    if not any(_documento_legivel(processo, doc) for doc in docs):
        return [(
            'Para avançar para "Aguardando Liquidação" é necessário documento orçamentário '
            'materialmente válido (arquivo existente, legível e não vazio).'
        )]
    return []


@guarda("notas_fiscais_aptas", "Ao menos um documento fiscal; todos atestados e com valores positivos.")
def notas_fiscais_aptas(obj):
    processo = obj
    notas = processo.notas_fiscais.all()
    if not notas.exists():
        return [(
            'Para avançar para "A Pagar - Pendente Autorização" é necessário que haja ao '
            'menos um documento fiscal vinculado ao processo.'
        )]
    erros = []
    nao_atestadas = notas.filter(atestada=False)
    if nao_atestadas.exists():
        nomes = ", ".join(nf.numero_nota_fiscal or f"(id {nf.pk})" for nf in nao_atestadas[:5])
        erros.append(
            "Todos os documentos fiscais devem estar atestados antes de avançar para "
            f'"A Pagar - Pendente Autorização". Documento(s) pendente(s): {nomes}.'
        )
    invalidas = [
        nf for nf in notas
        if nf.valor_bruto is None or nf.valor_liquido is None or nf.valor_bruto <= 0 or nf.valor_liquido <= 0
    ]
    if invalidas:
        nomes = ", ".join(nf.numero_nota_fiscal or f"(id {nf.pk})" for nf in invalidas[:5])
        erros.append(f"Documento(s) fiscal(is) com valor inválido (<= 0) impedem o avanço: {nomes}.")
    return erros


@guarda("prestacao_suprimento_encerrada", "Suprimento de fundos vinculado com a prestação de contas já aprovada.")
def prestacao_suprimento_encerrada(obj):
    from apps.suprimentos.fluxo import LIBERA_CONFERENCIA, tem_etiqueta

    processo = obj
    # Estados com a etiqueta ``libera_conferencia`` (workflows/suprimento_fundos.yaml): encerrado
    # (prestação aprovada) e cancelado.
    pendentes = [
        suprimento.pk for suprimento in processo.suprimentos.all()
        if not tem_etiqueta(suprimento, LIBERA_CONFERENCIA)
    ]
    if pendentes:
        ids = ", ".join(f"#{pk}" for pk in pendentes)
        return [(
            f"O suprimento de fundos {ids} ainda não teve a prestação de contas aprovada: a conferência "
            "do processo só avança depois que a prestação for encerrada."
        )]
    return []


@guarda("executor_diferente", "Quem executou certas etapas do registro não executa esta (ligada por configuração).")
def executor_diferente(obj, *, etapas: list, ligada_por: str = "", usuario=None):
    """Segregação de funções numa transição: barra quem já executou uma das ``etapas`` (códigos de
    transição) no mesmo registro. ``ligada_por`` nomeia a configuração (settings) que liga a regra,
    uma por uso, para cada etapa do fluxo ter a sua; vazio = sempre ligada."""
    from django.conf import settings
    from django.contrib.contenttypes.models import ContentType

    from commons.workflow.models import TransicaoRegistro

    if (ligada_por and not getattr(settings, ligada_por, False)) or not getattr(usuario, "pk", None):
        return []
    feitas = sorted(set(TransicaoRegistro.objects.filter(
        content_type=ContentType.objects.get_for_model(obj), object_id=obj.pk, usuario=usuario,
        transicao__in=etapas,
    ).values_list("transicao", flat=True)))
    if not feitas:
        return []
    from commons.workflow.api import get_workflow

    definicao = get_workflow(obj).definicao
    rotulos = ", ".join(
        f"'{definicao.transicoes[c].rotulo}'" if c in definicao.transicoes else f"'{c}'" for c in feitas)
    return [(
        f"Segregação de funções: você executou {rotulos} neste registro; esta etapa precisa ser feita "
        "por outra pessoa."
    )]


# Campos que mudam pelo próprio workflow (transições e seus efeitos), não por edição do processo.
_CAMPOS_DO_WORKFLOW = {"estado", "workflow_versao", "destino_autorizado", "destino_autorizado_em"}


def _alteracoes_do_usuario(historico, usuario, ignorar: set) -> bool:
    """True se ``usuario`` criou o registro ou alterou campo fora de ``ignorar`` (django-simple-history)."""
    anterior = None
    for registro in historico.order_by("history_date", "history_id"):
        if registro.history_user_id == usuario.pk:
            if registro.history_type == "+" or anterior is None:
                return True
            if registro.history_type == "~":
                mudados = {m.field for m in registro.diff_against(anterior).changes}
                if mudados - ignorar:
                    return True
        anterior = registro
    return False


@guarda("nao_alterou_o_registro", "Quem cadastrou ou editou o registro não executa esta etapa (ligada por configuração).")
def nao_alterou_o_registro(obj, *, ligada_por: str = "", ignorar: list | None = None, usuario=None):
    """Segregação de funções: barra quem criou o registro ou editou algum campo dele (as mudanças feitas
    pelo próprio workflow, como o estado, não contam). ``ligada_por`` nomeia a configuração que liga a regra."""
    from django.conf import settings

    if (ligada_por and not getattr(settings, ligada_por, False)) or not getattr(usuario, "pk", None):
        return []
    if not hasattr(obj, "history"):
        return []
    if not _alteracoes_do_usuario(obj.history.all(), usuario, _CAMPOS_DO_WORKFLOW | set(ignorar or ())):
        return []
    return [(
        "Segregação de funções: você cadastrou ou editou este registro; esta etapa precisa ser feita por "
        "outra pessoa."
    )]


@guarda("nao_alterou_destino_do_credor",
        "Quem alterou chave PIX ou conta bancária do credor não lança o pagamento (ligada por configuração).")
def nao_alterou_destino_do_credor(obj, *, ligada_por: str = "", janela_dias: int = 90, usuario=None):
    """Segregação de funções no lançamento: barra quem, nos últimos ``janela_dias``, alterou a chave PIX
    ou a conta do credor, ou os dados da conta bancária usada no processo. Cadastro novo conta como alteração."""
    from datetime import timedelta

    from django.conf import settings
    from django.utils import timezone

    if (ligada_por and not getattr(settings, ligada_por, False)) or not getattr(usuario, "pk", None):
        return []
    desde = timezone.now() - timedelta(days=janela_dias)
    processo = obj
    credor = processo.credor
    alterou = False
    if credor is not None:
        registros = credor.history.filter(history_date__gte=desde, history_user_id=usuario.pk)
        for registro in registros:
            anterior = registro.prev_record
            if registro.history_type == "+" or anterior is None:
                alterou = True
                break
            mudados = {m.field for m in registro.diff_against(anterior).changes}
            if mudados & {"chave_pix", "conta"}:
                alterou = True
                break
    contas = {c for c in (getattr(processo, "conta", None), getattr(credor, "conta", None)) if c is not None}
    if not alterou:
        alterou = any(
            conta.history.filter(history_date__gte=desde, history_user_id=usuario.pk).exists() for conta in contas)
    if not alterou:
        return []
    return [(
        "Segregação de funções: você alterou a chave PIX ou os dados bancários deste credor recentemente; "
        "o lançamento precisa ser feito por outra pessoa."
    )]


@guarda("prestacoes_das_diarias_aceitas", "Diárias vinculadas (ou dos reembolsos vinculados) com a prestação de contas já aceita.")
def prestacoes_das_diarias_aceitas(obj):
    """A diária é paga antes da viagem; a conferência espera os comprovantes da prestação aceita.

    Vale também para o reembolso de combustível, que segue a sua diária (regra decidida em 08/12/2026):
    o processo do reembolso só é conferido depois que a prestação da diária dele for aceita.
    """
    from apps.verbas_indenizatorias.constants import EstadoVerba
    from apps.verbas_indenizatorias.models import Diaria, PrestacaoContasDiaria

    processo = obj
    inativos = [EstadoVerba.CANCELADO, EstadoVerba.REJEITADA]
    ids_reembolsos = processo.reembolsos_combustivel.exclude(estado__in=inativos).values_list("diaria_id", flat=True)
    diarias = Diaria.objects.filter(
        Q(processo=processo) | Q(pk__in=ids_reembolsos)
    ).exclude(estado__in=inativos).distinct()
    aceitas = set(PrestacaoContasDiaria.objects.filter(
        diaria__in=diarias, estado=PrestacaoContasDiaria.ESTADO_ACEITA).values_list("diaria_id", flat=True))
    pendentes = sorted(pk for pk in diarias.values_list("pk", flat=True) if pk not in aceitas)
    if pendentes:
        ids = ", ".join(f"#{pk}" for pk in pendentes)
        return [(
            f"A diária {ids} ainda não teve a prestação de contas aceita: a conferência do processo só "
            "avança depois que o beneficiário prestar contas e a prestação for aceita."
        )]
    return []


@guarda("recolhimentos_impostos_completos", "Processo de impostos com relação, guia e comprovante por recolhimento.")
def recolhimentos_impostos_completos(obj, *, comprovante: bool = True):
    processo = obj
    from apps.pagamentos.validators import validar_completude_recolhimento_impostos

    return validar_completude_recolhimento_impostos(processo, exigir_comprovante=comprovante)


@guarda("recolhimento_confirmado", "Recolhimento de impostos com o comprovante confirmado pelo operador de retenções.")
def recolhimento_confirmado(obj):
    from apps.retencoes.services.impostos import verificar_recolhimento_confirmado

    return verificar_recolhimento_confirmado(obj)


@guarda("recolhimento_com_guia", "Processo de recolhimento de impostos com a guia anexada.")
def recolhimento_com_guia(obj):
    from apps.retencoes.services.impostos import verificar_guia_do_recolhimento

    return verificar_guia_do_recolhimento(obj)


@guarda("exige_documento_do_tipo", "Ao menos um documento anexado do tipo informado.")
def exige_documento_do_tipo(obj, *, tipo_documento: str, mensagem: str = ""):
    processo = obj
    if processo.documentos.filter(tipo__tipo_documento__iexact=tipo_documento).exists():
        return []
    return [mensagem or f'É necessário anexar ao menos um documento do tipo "{tipo_documento}".']


@guarda("comprovantes_somam_valor_liquido", "Soma dos comprovantes de pagamento igual ao valor líquido.")
def comprovantes_somam_valor_liquido(obj, *, tolerancia: str = "0.01"):
    processo = obj
    soma = sum(
        (c.valor_pago for c in processo.comprovantes_pagamento.all() if c.valor_pago is not None), Decimal(0)
    )
    valor_liquido = processo.valor_liquido or Decimal(0)
    diferenca = abs(soma - valor_liquido)
    if diferenca > Decimal(tolerancia):
        return [(
            f"Soma dos comprovantes de pagamento ({format_brl_currency(soma)}) é diferente do "
            f"valor líquido do processo ({format_brl_currency(valor_liquido)}). "
            f"Diferença: {format_brl_currency(diferenca)}."
        )]
    return []


@guarda("pagamento_ate_o_vencimento", "Pagamento (data informada ou hoje) não posterior ao vencimento.")
def pagamento_ate_o_vencimento(obj, *, data: str = "hoje", mensagem: str = ""):
    """Pagamento em atraso é vedado: vencimento >= data de pagamento (também validado em Processo.clean).

    ``data``: ``hoje`` (lançamento: o pagamento sai agora) ou ``data_pagamento`` (comprovante: data
    informada na baixa). Processo sem vencimento não é barrado por esta guarda.
    """
    processo = obj
    vencimento = processo.data_vencimento
    if not vencimento:
        return []
    if data == "data_pagamento":
        pagamento = processo.data_pagamento
        if isinstance(pagamento, str):
            pagamento = parse_date(pagamento)
    else:
        pagamento = timezone.localdate()
    if pagamento and pagamento > vencimento:
        return [mensagem or (
            f"Pagamento em atraso não é permitido: o vencimento foi em {vencimento:%d/%m/%Y} e o pagamento "
            f"seria em {pagamento:%d/%m/%Y}. Solicite ao credor a reemissão do documento com novo vencimento "
            "e atualize o vencimento do processo."
        )]
    return []


@guarda("empenho_ate_o_pagamento", "Empenho (data do SISCAC) não posterior ao pagamento (data informada ou hoje).")
def empenho_ate_o_pagamento(obj, *, data: str = "hoje", mensagem: str = ""):
    """É vedada despesa sem prévio empenho (Lei 4.320/1964, art. 60): data do empenho <= pagamento.

    Só a ordem empenho -> pagamento importa: empenho com data posterior à nota ou ao serviço é aceito.
    ``data``: ``hoje`` (lançamento) ou ``data_pagamento`` (comprovante). Processo sem data de empenho
    não é barrado por esta guarda.
    """
    processo = obj
    empenho = processo.data_empenho
    if not empenho:
        return []
    if data == "data_pagamento":
        pagamento = processo.data_pagamento
        if isinstance(pagamento, str):
            pagamento = parse_date(pagamento)
    else:
        pagamento = timezone.localdate()
    if pagamento and empenho > pagamento:
        return [mensagem or (
            f"O empenho tem data de {empenho:%d/%m/%Y}, posterior ao pagamento em {pagamento:%d/%m/%Y}. "
            "A despesa precisa estar empenhada antes do pagamento: confira a data do empenho no SISCAC."
        )]
    return []


# ---------------------------------------------------------------------------- efeitos
@guarda(
    "analise_conselho_registrada",
    "O relator registrou a análise do processo na reunião (ligada por configuração).",
)
def analise_conselho_registrada(obj, *, situacoes: list, ligada_por: str = ""):
    from django.conf import settings

    from apps.pagamentos.domain_models import AnaliseConselho

    if ligada_por and not getattr(settings, ligada_por, False):
        return []
    analise = AnaliseConselho.objects.filter(reuniao_id=obj.reuniao_conselho_id, processo=obj).first()
    if analise is not None and not analise.selecionada:
        return []  # modo risco: fora da amostra, o Conselho delibera sem análise individual
    if analise is None or analise.situacao not in situacoes:
        rotulos = dict(AnaliseConselho.SITUACAO_CHOICES)
        exigidas = " ou ".join(rotulos[s].lower() for s in situacoes)
        atual = rotulos[analise.situacao].lower() if analise else "sem análise"
        return [f"O processo #{obj.pk} precisa da análise do relator ({exigidas}); situação atual: {atual}."]
    return []


@guarda("destino_igual_ao_autorizado", "Destino do pagamento (PIX, conta, código de barras, credor) igual ao autorizado.")
def destino_igual_ao_autorizado(obj):
    from apps.pagamentos.services.destino_pagamento import divergencias_do_destino

    mudou = divergencias_do_destino(obj)
    if not mudou:
        return []
    return [(
        f"O destino do pagamento mudou depois da autorização ({', '.join(mudou)}). "
        "Para pagar ao novo destino, revogue o envio e submeta o processo a nova autorização."
    )]


@efeito("congelar_destino_pagamento", "Grava o destino do pagamento (PIX, conta, código de barras) autorizado.")
def congelar_destino_pagamento(obj, *, contexto):
    from apps.pagamentos.services.destino_pagamento import congelar_destino

    congelar_destino(obj)


@efeito("gerar_termo_processo",
        "Gera o PDF do termo e o anexa ao processo (sem duplicar; ``substituir`` troca o termo já gerado).")
def gerar_termo_processo(obj, *, contexto, modelo: str, arquivo: str, tipo_documento: str, substituir: bool = False):
    processo = obj
    from apps.pagamentos.services.processo_documentos import (
        gerar_anexo_por_tipo,
        remover_documento_automatico,
    )

    nome = arquivo.format(id=processo.id)
    if substituir:
        # Ex.: autorização conjunta: o termo da 1ª assinatura dá lugar ao termo com as duas.
        remover_documento_automatico(processo, nome)
    gerar_anexo_por_tipo(processo, modelo, processo, nome, tipo_documento)


@efeito("comprovante_para_o_recolhimento", "Liga o comprovante da baixa ao recolhimento de impostos do processo.")
def comprovante_para_o_recolhimento(obj, *, contexto):
    from apps.retencoes.services.impostos import vincular_comprovante_do_processo

    vincular_comprovante_do_processo(obj)


@efeito("integrar_dominios_vinculados", "Documentos e status de verbas/suprimentos vinculados ao processo.")
def integrar_dominios_vinculados(obj, *, contexto):
    processo = obj
    from apps.pagamentos.services.integracoes.processo_relacionados import (
        gerar_documentos_relacionados_por_transicao,
        sincronizar_relacoes_apos_transicao,
    )

    estados = contexto.workflow.definicao.estados
    origem = estados[contexto.origem].rotulo.upper() if contexto.origem in estados else ""
    destino = contexto.destino.rotulo.upper()
    gerar_documentos_relacionados_por_transicao(processo, origem, destino)
    sincronizar_relacoes_apos_transicao(processo, origem, destino, usuario=contexto.usuario)


@efeito("registrar_no_sistema_processos",
        "Enfileira o registro do processo no sistema de processos (ou o complemento, se já registrado).")
def registrar_no_sistema_processos(obj, *, contexto, cancelado: bool = False):
    from apps.pagamentos.integracao_sistema_processos import registrar_processo

    registrar_processo(obj, usuario=contexto.usuario, cancelado=cancelado, justificativa=contexto.justificativa)


@guarda("registro_externo_confirmado", "Processo registrado e confirmado no sistema de processos.")
def registro_externo_confirmado(obj, *, ligada_por: str = ""):
    from django.conf import settings

    from apps.pagamentos.integracao_sistema_processos import referencia_principal

    if ligada_por and not getattr(settings, ligada_por, False):
        return []
    ref = referencia_principal(obj)
    if ref is None or ref.confirmada_em is None:
        return [(f"O processo {obj.numero_gecap} ainda não tem registro confirmado no sistema de processos "
                 "(veja Integrações).")]
    return []
