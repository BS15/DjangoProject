"""Editor único de documentos de diária, reembolso, jeton e auxílio: configuração, formset e contexto.

Usa o mesmo editor do processo (``commons/partials/_documento_formset_generic.html``): arrastar
para ordenar, miniaturas, pré-visualização e confirmação no submit. A ordem é normalizada por
``reordenar_documentos`` ao gravar. Na diária, o editor guarda os documentos da solicitação (ex.: a
autorização exigida para viagem fora da jurisdição); os comprovantes da viagem vão na prestação de contas.
"""

from django.forms import ClearableFileInput, NumberInput, Select, inlineformset_factory
from django.shortcuts import get_object_or_404

from apps.pagamentos.forms import DocumentoProcessoInlineForm
from apps.verbas_indenizatorias.constants import EstadoVerba

from ..shared.registry import (
    _VERBA_CONFIG,
    _VERBA_PERMISSION_MAP,
    _get_tipos_documento_verbas,
)

TIPOS_COM_EDITOR = {
    "diaria": {
        "rotulo": "Diária",
        "detalhe_url": "verbas_indenizatorias:diaria_detail",
        "action_url": "verbas_indenizatorias:diaria_documentos_action",
    },
    "reembolso": {
        "rotulo": "Reembolso",
        "detalhe_url": "verbas_indenizatorias:reembolso_detail",
        "action_url": "verbas_indenizatorias:reembolso_documentos_action",
    },
    "jeton": {
        "rotulo": "Jeton",
        "detalhe_url": "verbas_indenizatorias:jeton_detail",
        "action_url": "verbas_indenizatorias:jeton_documentos_action",
    },
    "auxilio": {
        "rotulo": "Auxílio",
        "detalhe_url": "verbas_indenizatorias:auxilio_detail",
        "action_url": "verbas_indenizatorias:auxilio_documentos_action",
    },
}
"""Rotas: ``<tipo>_documentos_detail`` (GET, no hub da verba) e ``<tipo>_documentos_action`` (POST)."""

PREFIXO = "documento"


def formset_class(tipo_verba):
    cfg = _VERBA_CONFIG[tipo_verba]
    return inlineformset_factory(
        cfg["model"],
        cfg["doc_model"],
        form=DocumentoProcessoInlineForm,
        fk_name=cfg["doc_fk"],
        fields=["tipo", "ordem", "arquivo"],
        extra=1,
        can_delete=True,
        widgets={
            "tipo": Select(attrs={"class": "form-select form-select-sm"}),
            "ordem": NumberInput(attrs={"class": "form-control form-control-sm", "style": "width: 60px"}),
            "arquivo": ClearableFileInput(attrs={"class": "form-control form-control-sm"}),
        },
    )


def verba_aceita_documentos(verba):
    """Documentos só mudam enquanto a verba está em rascunho (antes de pedir autorização)."""
    return verba.estado == EstadoVerba.RASCUNHO


def resolver_verba(tipo_verba, pk):
    cfg = _VERBA_CONFIG[tipo_verba]
    verba = get_object_or_404(cfg["model"].objects.select_related("beneficiario"), id=pk)
    return verba, cfg, TIPOS_COM_EDITOR[tipo_verba]


def montar_contexto(tipo_verba, verba, cfg, meta, formset):
    return {
        "tipo_verba": tipo_verba,
        "verba": verba,
        "rotulo": meta["rotulo"],
        "url_detalhe": meta["detalhe_url"],
        "url_action": meta["action_url"],
        "documento_formset": formset,
        "tipos_documento": _get_tipos_documento_verbas(),
        "chave_download": cfg["doc_tipo_seguro"],
        "pode_interagir": verba_aceita_documentos(verba),
    }




def permissao_do_tipo(tipo_verba):
    return _VERBA_PERMISSION_MAP[tipo_verba]


def novo_formset(tipo_verba, verba, data=None, files=None):
    return formset_class(tipo_verba)(
        data, files, instance=verba, prefix=PREFIXO, form_kwargs={"tipo_queryset": _get_tipos_documento_verbas()}
    )


TEMPLATE = "verbas/editar_documentos_verba.html"
