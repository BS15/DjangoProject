"""Posicionamento direto de estado, só para carga de dados: fixtures, gerador de dados fictícios e testes.

Fora do motor, é o único caminho que grava ``estado`` sem transição. Não roda papel, guardas nem
efeitos; registra um ``TransicaoRegistro`` com ``transicao="__carga__"`` para que a trilha mostre
de onde veio o estado. Não use em views nem serviços: neles o estado muda por
``get_workflow(obj).executar(...)``.
"""

from __future__ import annotations

from django.db import transaction

from .api import get_workflow
from .excecoes import TransicaoBloqueada


def posicionar(obj, estado: str, usuario=None):
    """Grava ``obj`` (novo ou existente) no ``estado`` informado e registra a carga."""
    from .engine import _content_type
    from .models import TransicaoRegistro

    wf = get_workflow(obj.__class__ if obj.pk is None else obj)
    if estado not in wf.definicao.estados:
        raise TransicaoBloqueada([f"Estado '{estado}' não existe no workflow {wf.nome}."])
    origem = obj.estado
    with transaction.atomic():
        obj.estado = estado
        obj.workflow_versao = obj.workflow_versao or wf.definicao.versao
        obj._transicao_em_curso = True
        try:
            if obj.pk is None:
                obj.save()
            else:
                obj.save(update_fields=["estado", "workflow_versao"])
        finally:
            obj._transicao_em_curso = False
        obj._estado_carregado = estado
        TransicaoRegistro.objects.create(
            content_type=_content_type(obj), object_id=obj.pk, workflow=wf.nome,
            workflow_versao=obj.workflow_versao, transicao="__carga__", estado_origem=origem or "",
            estado_destino=estado, usuario=usuario if getattr(usuario, "pk", None) else None,
        )
    return obj
