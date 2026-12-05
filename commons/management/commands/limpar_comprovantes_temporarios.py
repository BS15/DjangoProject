"""Remove páginas fatiadas de comprovantes que nunca foram vinculadas.

``split_pdf_to_temp_pages`` grava cada página em ``temp/temp_comprovante_*``; só as
usadas numa vinculação bem-sucedida são apagadas. As demais contêm dados bancários
e CPF/CNPJ de terceiros e não devem permanecer no storage. Agende este comando
(ex.: cron diário) — ver docs/operacoes/deploy.md.
"""

from datetime import timedelta

from django.core.files.storage import default_storage
from django.core.management.base import BaseCommand
from django.utils import timezone

PASTA = "temp"
PREFIXO = "temp_comprovante_"


class Command(BaseCommand):
    help = "Remove temp/temp_comprovante_* com mais de N horas (padrão 24)."

    def add_arguments(self, parser):
        parser.add_argument("--horas", type=int, default=24, help="Idade mínima, em horas, do arquivo a remover.")
        parser.add_argument("--dry-run", action="store_true", help="Apenas lista o que seria removido.")

    def handle(self, *args, horas, dry_run, **options):
        if horas < 1:
            self.stderr.write("--horas deve ser >= 1 (o operador pode estar vinculando agora).")
            return

        limite = timezone.now() - timedelta(hours=horas)
        try:
            _, arquivos = default_storage.listdir(PASTA)
        except FileNotFoundError:
            arquivos = []

        removidos = 0
        for nome in sorted(arquivos):
            if not nome.startswith(PREFIXO):
                continue
            caminho = f"{PASTA}/{nome}"
            if default_storage.get_modified_time(caminho) >= limite:
                continue
            if not dry_run:
                default_storage.delete(caminho)
            removidos += 1
            self.stdout.write(f"{'(dry-run) ' if dry_run else ''}removido: {caminho}")

        verbo = "seriam removidos" if dry_run else "removidos"
        self.stdout.write(self.style.SUCCESS(f"{removidos} arquivo(s) temporário(s) {verbo}."))
