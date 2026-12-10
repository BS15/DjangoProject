"""Tela Integrações (envios, referências, conciliação) e o aviso assinado do sistema de processos."""

from __future__ import annotations

import hashlib
import hmac
import json
import logging

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import permission_required
from django.core.exceptions import ValidationError
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from commons.integracoes import conciliacao, fila
from commons.integracoes.models import EnvioExterno, ReferenciaExterna
from commons.integracoes.sistema_processos import ErroIntegracao, obter_backend

logger = logging.getLogger(__name__)
PERM = "integracoes.pode_administrar_integracoes"


@require_GET
@permission_required(PERM, raise_exception=True)
def integracoes_view(request: HttpRequest) -> HttpResponse:
    backend = obter_backend()
    situacao = request.GET.get("situacao", "")
    envios = EnvioExterno.objects.select_related("content_type", "criado_por")
    if situacao:
        envios = envios.filter(situacao=situacao)
    contagem = {s: EnvioExterno.objects.filter(situacao=s).count() for s, _ in EnvioExterno.SITUACAO_CHOICES}
    return render(request, "integracoes/integracoes.html", {
        "backend": backend, "saude": backend.verificar_conexao(), "envios": envios[:200], "situacao": situacao,
        "situacoes": EnvioExterno.SITUACAO_CHOICES, "contagem": contagem,
        "referencias": ReferenciaExterna.objects.select_related("content_type")[:100],
        "eh_falso": backend.nome == "falso",
    })


@require_GET
@permission_required(PERM, raise_exception=True)
def conciliacao_view(request: HttpRequest) -> HttpResponse:
    itens = conciliacao.conciliar()
    if request.GET.get("formato") == "xlsx":
        resposta = HttpResponse(conciliacao.planilha(itens),
                                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        resposta["Content-Disposition"] = 'attachment; filename="conciliacao_sistema_processos.xlsx"'
        return resposta
    por_categoria = {}
    for item in itens:
        por_categoria.setdefault(item.categoria, []).append(item)
    return render(request, "integracoes/conciliacao.html", {
        "backend": obter_backend(), "itens": itens, "por_categoria": por_categoria,
        "categorias": conciliacao.CATEGORIAS,
    })


@require_POST
@permission_required(PERM, raise_exception=True)
def reenviar_envio_action(request: HttpRequest, pk: int) -> HttpResponse:
    envio = fila.reenviar(get_object_or_404(EnvioExterno, pk=pk), request.user)
    if envio.situacao == EnvioExterno.ENVIADO:
        messages.success(request, f"{envio} enviado.")
    else:
        messages.error(request, f"Falhou de novo: {envio.ultimo_erro}")
    return redirect("integracoes:painel")


@require_POST
@permission_required(PERM, raise_exception=True)
def desistir_envio_action(request: HttpRequest, pk: int) -> HttpResponse:
    try:
        fila.desistir(get_object_or_404(EnvioExterno, pk=pk), justificativa=request.POST.get("justificativa", ""),
                      usuario=request.user)
        messages.success(request, "Envio marcado como desistido.")
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
    return redirect("integracoes:painel")


@require_POST
@permission_required(PERM, raise_exception=True)
def sincronizar_action(request: HttpRequest) -> HttpResponse:
    """Faz agora o que o cron faz: envia pendentes, busca demandas e consulta pareceres."""
    from apps.demandas.integracao_sistema_processos import receber_demandas
    from apps.pagamentos.integracao_sistema_processos import verificar_pareceres

    enviados = fila.enviar_pendentes()
    recebidos = receber_demandas()
    pareceres = verificar_pareceres()
    messages.success(request, f"Envios: {enviados['enviados']} ok, {enviados['erros']} com erro. "
                              f"Demandas: {recebidos['nova']} nova(s), {recebidos['reenvio']} reenvio(s). "
                              f"Pareceres assinados: {pareceres['assinados']}.")
    return redirect("integracoes:painel")


@require_POST
@permission_required(PERM, raise_exception=True)
def simular_demanda_action(request: HttpRequest) -> HttpResponse:
    """Só com o sistema falso (desenvolvimento): cria uma demanda "chegando do 1Doc" com um PDF."""
    from commons.integracoes.sistema_processos.falso import SistemaProcessosFalso

    if obter_backend().nome != "falso":
        messages.error(request, "Disponível só com o sistema de processos falso.")
        return redirect("integracoes:painel")
    arquivo = request.FILES.get("arquivo")
    if not arquivo:
        messages.error(request, "Anexe o PDF da demanda.")
        return redirect("integracoes:painel")
    registro = SistemaProcessosFalso.criar_demanda(
        assunto=request.POST.get("assunto") or "Pagamento de nota fiscal",
        remetente=request.POST.get("remetente") or "Setor solicitante", documentos=[(arquivo.name, arquivo.read())])
    messages.success(request, f"Demanda {registro.protocolo} criada no sistema falso. Use \"Sincronizar agora\".")
    return redirect("integracoes:painel")


# ---------------------------------------------------------------------------------- aviso (webhook)
def assinatura(corpo: bytes, segredo: str) -> str:
    return hmac.new(segredo.encode(), corpo, hashlib.sha256).hexdigest()


@csrf_exempt
@require_POST
def aviso_view(request: HttpRequest) -> HttpResponse:
    """Aviso do sistema de processos (tarefa de serviço BPMN). Autenticado por HMAC-SHA256 do corpo.

    O corpo só diz o que mudou (``{"evento": "demanda", "id": "..."}`` ou ``{"evento": "parecer"}``);
    o conteúdo é buscado pelo adaptador, nunca lido do aviso.
    """
    segredo = getattr(settings, "SISTEMA_PROCESSOS_WEBHOOK_SEGREDO", "") or ""
    recebida = request.headers.get("X-Assinatura", "")
    if not segredo or not hmac.compare_digest(assinatura(request.body, segredo), recebida):
        logger.warning("Aviso do sistema de processos recusado: assinatura inválida.")
        return JsonResponse({"erro": "assinatura inválida"}, status=403)
    try:
        corpo = json.loads(request.body or b"{}")
    except ValueError:
        return JsonResponse({"erro": "JSON inválido"}, status=400)
    evento = corpo.get("evento")
    try:
        if evento == "demanda" and corpo.get("id"):
            from apps.demandas.integracao_sistema_processos import receber_uma

            demanda, situacao = receber_uma(str(corpo["id"]))
            return JsonResponse({"situacao": situacao, "demanda": demanda.pk if demanda else None})
        if evento == "parecer":
            from apps.pagamentos.integracao_sistema_processos import verificar_pareceres

            return JsonResponse(verificar_pareceres())
    except ErroIntegracao as exc:
        return JsonResponse({"erro": str(exc)}, status=502)
    return JsonResponse({"erro": "evento desconhecido"}, status=400)
