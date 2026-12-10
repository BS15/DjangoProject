"""Telas genéricas do fluxo de processo, montadas só a partir da definição de workflow.

* ``painel_fluxo_view``: fila de qualquer painel do YAML (painel sem ``url`` abre aqui), com as
  transições em lote que o usuário pode acionar a partir dos estados do painel.
* ``executar_transicao_action``: executa no processo uma transição do fluxo, com justificativa e
  os campos de ``formulario:`` declarados (inclusive anexo).
* ``acoes_do_usuario``: transições que o Hub do processo oferece ao usuário.

Transições cuja ação tem tela especializada (``fluxo.ACOES_USADAS``) não são oferecidas aqui: a
tela especializada faz trabalho próprio antes de transicionar (empenho, lançamento, pauta do
conselho). Para uma transição nova (ou renomeada sem ``acao:``), estas telas bastam.
"""

from __future__ import annotations

import logging
from urllib.parse import urlsplit

from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import UploadedFile
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_GET, require_POST

from apps.pagamentos import fluxo
from apps.pagamentos.domain_models import DocumentoProcesso, Processo, TiposDeDocumento
from apps.pagamentos.views.acesso_fluxo import exige_ver_processos
from commons.ui.fluxo import (
    PainelNaoConfigurado,
    filtro_painel,
    registrar_tela_generica,
    usuario_tem_papel,
)
from commons.workflow.api import get_workflow
from commons.workflow.excecoes import TransicaoBloqueada

logger = logging.getLogger(__name__)

registrar_tela_generica(fluxo.PROCESSO_PAGAMENTO, "pagamentos:painel_fluxo")


def _genericas(transicoes):
    return [t for t in transicoes if t.acao not in fluxo.ACOES_USADAS]


def acoes_do_usuario(processo, usuario):
    """Transições genéricas que o usuário pode acionar agora no processo (sem rodar guardas)."""
    try:
        return _genericas(get_workflow(processo).transicoes_disponiveis(processo, usuario))
    except LookupError:
        return []


def _painel(codigo):
    defn = fluxo.vigente()
    painel = defn.paineis.get(codigo)
    if painel is None:
        raise Http404("Painel não configurado.")
    return defn, painel


@exige_ver_processos
@require_GET
def painel_fluxo_view(request, codigo):
    defn, painel = _painel(codigo)
    if not usuario_tem_papel(request.user, defn, painel.papel):
        raise PermissionDenied
    try:
        processos = Processo.objects.filter(filtro_painel(fluxo.PROCESSO_PAGAMENTO, codigo))
    except PainelNaoConfigurado as exc:
        raise Http404(str(exc)) from exc
    processos = processos.select_related("credor").order_by("-id")
    wf = get_workflow(fluxo.PROCESSO_PAGAMENTO)
    em_lote = {}
    for estado in painel.estados:
        for t in _genericas(defn.transicoes_de(estado)):
            if t.em_lote and not t.automatica and not t.exige_justificativa and not t.formulario \
                    and wf.usuario_tem_papel(request.user, t.papel):
                em_lote[t.codigo] = t
    return render(request, "pagamentos/painel_fluxo.html", {
        "painel": painel,
        "processos": processos,
        "transicoes_lote": list(em_lote.values()),
    })


@exige_ver_processos
@require_POST
def executar_lote_fluxo_action(request, codigo):
    defn, painel = _painel(codigo)
    if not usuario_tem_papel(request.user, defn, painel.papel):
        raise PermissionDenied
    transicao = defn.transicoes.get(request.POST.get("transicao", ""))
    if transicao is None or transicao.acao in fluxo.ACOES_USADAS or not transicao.em_lote:
        messages.error(request, "Transição inválida para execução em lote.")
        return redirect("pagamentos:painel_fluxo", codigo=codigo)
    ids = [int(i) for i in request.POST.getlist("processos_selecionados") if str(i).isdigit()]
    processos = Processo.objects.filter(filtro_painel(fluxo.PROCESSO_PAGAMENTO, codigo), id__in=ids)
    feitos, recusas = 0, []
    for processo in processos:
        try:
            processo.transicionar(transicao.codigo, request.user)
            feitos += 1
        except TransicaoBloqueada as exc:
            recusas.append(f"#{processo.pk}: {' '.join(exc.erros)}")
    if feitos:
        messages.success(request, f'{feitos} processo(s): "{transicao.rotulo}" executada.')
    for recusa in recusas:
        messages.error(request, recusa)
    if not feitos and not recusas:
        messages.warning(request, "Nenhum processo selecionado está neste painel.")
    return redirect("pagamentos:painel_fluxo", codigo=codigo)


def _anexar(processo, campo, arquivo: UploadedFile):
    tipo, _ = TiposDeDocumento.objects.get_or_create(
        tipo_documento__iexact=campo.tipo_documento, defaults={"tipo_documento": campo.tipo_documento},
    )
    documento = DocumentoProcesso.objects.create(
        processo=processo, tipo=tipo, ordem=processo.documentos.count() + 1, arquivo=arquivo,
    )
    return str(documento.pk)


@exige_ver_processos
@require_POST
def executar_transicao_action(request, pk, transicao):
    processo = get_object_or_404(Processo, pk=pk)
    voltar = request.POST.get("next") or ""
    if not url_has_allowed_host_and_scheme(voltar, allowed_hosts={request.get_host()}) \
            or not urlsplit(voltar).path.startswith("/"):
        voltar = reverse("pagamentos:process_detail", kwargs={"pk": pk})
    try:
        defn = fluxo.definicao_do(processo)
    except LookupError:
        raise Http404("Workflow do processo não carregado.") from None
    t = defn.transicoes.get(transicao)
    if t is None or t.acao in fluxo.ACOES_USADAS:
        messages.error(request, "Esta transição não é executada por aqui: use a tela da etapa.")
        return redirect(voltar)
    # Papel conferido antes de gravar anexos: o motor confere de novo na transição.
    if not t.automatica and not get_workflow(processo).usuario_tem_papel(request.user, t.papel):
        raise PermissionDenied
    dados = {}
    for campo in t.formulario:
        if campo.tipo == "anexo":
            continue
        valor = request.POST.get(campo.nome)
        if campo.tipo == "booleano":
            valor = "on" if valor else ""
        if valor not in (None, ""):
            dados[campo.nome] = valor
    try:
        with transaction.atomic():
            for campo in t.formulario:
                if campo.tipo == "anexo" and request.FILES.get(campo.nome):
                    dados[campo.nome] = _anexar(processo, campo, request.FILES[campo.nome])
            processo.transicionar(t.codigo, request.user, justificativa=request.POST.get("justificativa", ""),
                                  dados=dados)
    except ValidationError as exc:
        for erro in exc.messages:
            messages.error(request, erro)
        return redirect(voltar)
    logger.info("mutation=transicao_generica processo_id=%s transicao=%s user_id=%s", pk, t.codigo, request.user.pk)
    messages.success(request, f'"{t.rotulo}" executada: processo #{pk} em "{processo.rotulo_estado}".')
    return redirect(voltar)


__all__ = ["acoes_do_usuario", "executar_lote_fluxo_action", "executar_transicao_action", "painel_fluxo_view"]
