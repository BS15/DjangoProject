"""Ciclo de vida das páginas fatiadas — docs/desenvolvedor/processamento_comprovantes_pagamento.md §9."""

import os
import time
from io import StringIO

import pytest
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.management import call_command

pytestmark = pytest.mark.django_db


def _envelhecer(caminho, horas):
    momento = time.time() - horas * 3600
    os.utime(default_storage.path(caminho), (momento, momento))


def _limpar(*args):
    saida = StringIO()
    call_command("limpar_comprovantes_temporarios", *args, stdout=saida)
    return saida.getvalue()


def test_remove_so_temporarios_de_comprovante_antigos():
    antigo = default_storage.save("temp/temp_comprovante_aaaa1111_pag1.pdf", ContentFile(b"%PDF-1.4"))
    recente = default_storage.save("temp/temp_comprovante_bbbb2222_pag1.pdf", ContentFile(b"%PDF-1.4"))
    alheio = default_storage.save("temp/outro_arquivo.pdf", ContentFile(b"%PDF-1.4"))
    _envelhecer(antigo, 30)
    _envelhecer(alheio, 30)

    _limpar("--horas", "24")

    assert not default_storage.exists(antigo)
    assert default_storage.exists(recente)
    assert default_storage.exists(alheio)


def test_dry_run_nao_remove():
    antigo = default_storage.save("temp/temp_comprovante_cccc3333_pag1.pdf", ContentFile(b"%PDF-1.4"))
    _envelhecer(antigo, 30)

    saida = _limpar("--dry-run")

    assert default_storage.exists(antigo)
    assert "seriam removidos" in saida
