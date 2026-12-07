"""Funções auxiliares privadas para o módulo de pré-pagamento."""

import os
from datetime import datetime
from urllib.parse import urlsplit

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import F
from django.shortcuts import redirect
from django.utils.http import url_has_allowed_host_and_scheme

from apps.pagamentos.domain_models import (
    DocumentoOrcamentario,
    DocumentoProcesso,
    TiposDeDocumento,
)

TIPO_DOCUMENTO_ORCAMENTARIO = "DOCUMENTOS ORÇAMENTÁRIOS"


def _salvar_processo_completo(processo_form, mutator_func=None, **formsets):
    """Salva a capa do processo e quaisquer formsets em transação atômica.

    Aplica `mutator_func` antes do primeiro `.save()`, permitindo que regras de
    negócio (ex.: definir status) sejam injetadas sem poluir a view.
    Aceita formsets como kwargs nomeados — agnóstico ao número e tipo deles.

    Retorna a instância de `Processo` persistida.
    """
    with transaction.atomic():
        processo = processo_form.save(commit=False)

        if mutator_func:
            mutator_func(processo)

        processo.save()

        for formset in formsets.values():
            if formset:
                formset.instance = processo
                formset.save()

        # Empenho informado na capa (com o PDF do SISCAC) só pode ser gravado
        # depois que o processo existe; ver BUG-062.
        salvar_empenho = getattr(processo_form, "salvar_empenho", None)
        if salvar_empenho:
            salvar_empenho(processo)

        return processo


def _registrar_empenho_e_anexar_siscac(processo, n_empenho, data_empenho_str, siscac_file, ano_exercicio=None):
    """Grava nota de empenho e data no processo e, opcionalmente, anexa o SISCAC.

    Quando `siscac_file` é fornecido, insere o arquivo como tipo
    "DOCUMENTOS ORÇAMENTÁRIOS" na posição 1 (incrementando as ordens dos demais
    via expressão `F()`) e cria o `DocumentoOrcamentario` com o mesmo PDF e os
    metadados do empenho.

    Sem `siscac_file`, os metadados são registrados sobre o documento
    orçamentário já existente; se o processo só tiver o PDF orçamentário anexado
    como documento comum, esse arquivo é usado como lastro. Sem nenhum documento
    orçamentário, levanta `ValidationError` (a view converte em mensagem).
    """
    data_empenho = datetime.strptime(data_empenho_str, "%Y-%m-%d").date()  # noqa: DTZ007 — data sem horário, fuso irrelevante
    ano_exercicio = ano_exercicio or data_empenho.year
    tipo_doc, _ = TiposDeDocumento.objects.get_or_create(
        tipo_documento__iexact=TIPO_DOCUMENTO_ORCAMENTARIO,
        defaults={"tipo_documento": TIPO_DOCUMENTO_ORCAMENTARIO},
    )

    if siscac_file:
        processo.documentos.all().update(ordem=F("ordem") + 1)
        DocumentoProcesso.objects.create(
            processo=processo, arquivo=siscac_file, tipo=tipo_doc, ordem=1
        )
        _criar_documento_orcamentario(processo, siscac_file, tipo_doc, n_empenho, data_empenho, ano_exercicio)
    elif _documento_orcamentario_completo(processo):
        processo.registrar_documento_orcamentario(
            numero_nota_empenho=n_empenho,
            data_empenho=data_empenho,
            ano_exercicio=ano_exercicio,
        )
    else:
        anexo = (
            processo.documentos.filter(tipo__tipo_documento__iexact=TIPO_DOCUMENTO_ORCAMENTARIO)
            .exclude(arquivo="")
            .order_by("-id")
            .first()
        )
        if anexo is None:
            raise ValidationError(
                "Anexe o PDF do SISCAC (documento orçamentário) para registrar o empenho."
            )
        _criar_documento_orcamentario(processo, anexo.arquivo, anexo.tipo, n_empenho, data_empenho, ano_exercicio)

    processo.save()


def _documento_orcamentario_completo(processo):
    """Indica se o processo já tem documento orçamentário com arquivo e tipo."""
    atual = processo.documento_orcamentario_principal
    return bool(atual and atual.arquivo and atual.tipo_id)


def _criar_documento_orcamentario(processo, arquivo, tipo, n_empenho, data_empenho, ano_exercicio):
    """Cria o `DocumentoOrcamentario` com cópia própria do PDF.

    A cópia evita que a exclusão do anexo comum (que remove o arquivo físico)
    deixe o documento orçamentário sem arquivo.
    """
    arquivo.open("rb")
    arquivo.seek(0)
    conteudo = arquivo.read()
    arquivo.seek(0)
    nome = os.path.basename(arquivo.name or "siscac.pdf")
    return DocumentoOrcamentario.objects.create(
        processo=processo,
        arquivo=ContentFile(conteudo, name=nome),
        tipo=tipo,
        numero_nota_empenho=n_empenho,
        data_empenho=data_empenho,
        ano_exercicio=ano_exercicio,
    )


def _eh_processo_de_verbas(processo):
    """Indica se o processo é editado pelo módulo de Verbas Indenizatórias."""
    return bool(
        getattr(processo, "tipo_pagamento_id", None)
        and processo.tipo_pagamento
        and (processo.tipo_pagamento.tipo_pagamento or "").upper() == "VERBAS INDENIZATÓRIAS"
    )


def regras_edicao_processo(processo):
    """Regras de edição do processo, sem efeitos colaterais.

    Retorna `{"bloqueado", "verbas", "somente_documentos"}`. Usado pelas guardas dos
    spokes de edição e pelo Hub para decidir quais cartões exibir.
    """
    bloqueado = processo.bloqueio == "total"
    return {
        "bloqueado": bloqueado,
        "verbas": not bloqueado and _eh_processo_de_verbas(processo),
        "somente_documentos": processo.bloqueio == "somente_documentos",
    }


def _validar_regras_edicao_processo(request, processo, status_inicial):
    """Aplica as regras de guarda da edição e retorna `(redirect | None, somente_documentos)`.

    Possíveis saídas:
    - Status bloqueado → redireciona para home com mensagem de erro.
    - Tipo de pagamento "VERBAS INDENIZATÓRIAS" → redireciona para o editor específico.
    - Estado com bloqueio `somente_documentos` → `somente_documentos=True`, sem redirect.
    - Demais casos → `(None, False)`, edição completa liberada.
    """
    if processo.bloqueio == "total":
        messages.error(
            request,
            f'O processo #{processo.id} está em "{processo.rotulo_estado}" e não pode ser editado. '
            "Alterações nesses processos devem ser tratadas pela interface de contingência.",
        )
        return redirect("pagamentos:home_detail"), False

    if _eh_processo_de_verbas(processo):
        return redirect("verbas_indenizatorias:processo_verbas_detail", pk=processo.id), False

    return None, processo.bloqueio == "somente_documentos"


def _redirect_seguro_ou_fallback(request, next_url, fallback_name, pk):
    """Redireciona para `next` quando seguro; caso contrário usa rota fallback."""
    next_url = (next_url or "").strip()
    # Evita tratar nome de rota (ex.: "processo_edit_detail") como destino válido.
    if next_url and url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}) and urlsplit(next_url).path.startswith("/"):
        return redirect(next_url)
    return redirect(fallback_name, pk=pk)
