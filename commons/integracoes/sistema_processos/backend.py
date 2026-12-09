"""Escolha do backend pela configuração da instalação (``SISTEMA_PROCESSOS_BACKEND``)."""

from __future__ import annotations

from django.conf import settings
from django.utils.module_loading import import_string

PADRAO = "commons.integracoes.sistema_processos.sem.SemSistemaProcessos"


def obter_backend():
    caminho = getattr(settings, "SISTEMA_PROCESSOS_BACKEND", "") or PADRAO
    return import_string(caminho)()
