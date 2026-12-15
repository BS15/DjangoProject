"""Regenera os trechos de docs/ gerados a partir das definições de workflow (diagramas e tabelas)."""

from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from commons.workflow.documentacao import atualizar


class Command(BaseCommand):
    help = ("Reescreve os trechos <!-- workflow-doc:... --> de docs/ a partir dos YAML de workflow. "
            "Com --verificar, não escreve e falha se algum trecho estiver desatualizado.")

    def add_arguments(self, parser):
        parser.add_argument("--verificar", action="store_true", help="Só verifica (exit 1 se desatualizado).")
        parser.add_argument("--docs", default=None, help="Pasta da documentação (padrão: <raiz>/docs).")

    def handle(self, *args, **options):
        raiz = Path(options["docs"]) if options["docs"] else Path(settings.BASE_DIR) / "docs"
        alterados = atualizar(raiz, escrever=not options["verificar"])
        nomes = ", ".join(str(p.relative_to(raiz)) for p in alterados)
        if options["verificar"]:
            if alterados:
                raise CommandError(f"Documentação de workflow desatualizada: {nomes}. "
                                   "Rode `python manage.py workflow_documentar`.")
            self.stdout.write("Documentação de workflow em dia.")
        elif alterados:
            self.stdout.write(f"Atualizados: {nomes}")
        else:
            self.stdout.write("Nada a atualizar.")
