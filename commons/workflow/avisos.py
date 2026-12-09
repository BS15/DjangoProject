"""Registro de avisos reconhecidos ("Estou ciente"): o que não bloqueia, mas fica gravado."""

from __future__ import annotations

from django.contrib.contenttypes.models import ContentType

from commons.workflow.models import AvisoReconhecido


def registrar_avisos(obj, avisos, usuario, *, contexto: str = "", codigo_padrao: str = "aviso") -> list:
    """Grava cada aviso reconhecido em ``obj``.

    ``avisos`` aceita dicionários ``{"codigo", "mensagem"}`` ou textos (que recebem ``codigo_padrao``).
    """
    if not avisos or obj is None or obj.pk is None:
        return []
    ct = ContentType.objects.get_for_model(obj)
    registros = []
    for aviso in avisos:
        if isinstance(aviso, dict):
            codigo, mensagem = aviso.get("codigo") or codigo_padrao, aviso.get("mensagem") or ""
        else:
            codigo, mensagem = codigo_padrao, str(aviso)
        registros.append(AvisoReconhecido(content_type=ct, object_id=obj.pk, codigo=codigo[:60], mensagem=mensagem,
                                          contexto=contexto[:80], usuario=usuario if getattr(usuario, "pk", None)
                                          else None))
    return AvisoReconhecido.objects.bulk_create(registros)


def avisos_do_objeto(obj):
    return AvisoReconhecido.do_objeto(obj).select_related("usuario")


__all__ = ["avisos_do_objeto", "registrar_avisos"]
