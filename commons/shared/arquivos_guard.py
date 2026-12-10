"""Validação de arquivo novo em todo ``save()``, não só em formulários.

Validadores de campo só rodam em ``full_clean()``/``ModelForm``; ``objects.create(arquivo=...)`` e
atribuições diretas gravavam qualquer arquivo. Este receptor de ``pre_save`` roda os validadores de
cada ``FileField`` cujo arquivo ainda não foi gravado no storage, antes de o campo gravá-lo.
"""

from functools import cache

from django.db import models
from django.db.models.signals import pre_save


@cache
def _campos_de_arquivo_validados(modelo) -> tuple:
    return tuple(
        campo for campo in modelo._meta.concrete_fields
        if isinstance(campo, models.FileField) and campo.validators
    )


def validar_arquivos_novos(sender, instance, raw=False, **kwargs):
    if raw:  # loaddata
        return
    for campo in _campos_de_arquivo_validados(sender):
        arquivo = getattr(instance, campo.attname, None)
        if not arquivo or getattr(arquivo, "_committed", True):
            continue
        for validador in campo.validators:
            validador(arquivo.file if hasattr(arquivo, "file") else arquivo)


def conectar():
    pre_save.connect(validar_arquivos_novos, dispatch_uid="validar_arquivos_novos_pre_save")
