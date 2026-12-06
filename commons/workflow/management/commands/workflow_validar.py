"""Valida definições e overlays de workflow (usar em CI)."""

from django.core.management.base import BaseCommand, CommandError

from commons.workflow.carregador import carregar
from commons.workflow.registro import CATALOGO


class Command(BaseCommand):
    help = "Valida todas as definições de workflow e overlays da instalação."

    def handle(self, *args, **options):
        repo, falhas = carregar()
        for nome, versoes in sorted(repo.definicoes.items()):
            for versao, d in sorted(versoes.items()):
                vigente = " (vigente)" if repo.vigentes.get(nome) == versao else ""
                obrig = len(CATALOGO.obrigatorias.get(nome, []))
                self.stdout.write(self.style.SUCCESS(
                    f"OK  {nome}@{versao}{vigente}: {len(d.estados)} estados, {len(d.transicoes)} transições, "
                    f"{len(d.papeis)} papéis, {obrig} guarda(s) obrigatória(s)"
                ))
        for falha in falhas:
            self.stderr.write(self.style.ERROR(str(falha)))
        if falhas:
            raise CommandError(f"{len(falhas)} definição(ões) inválida(s).")
        if not repo.definicoes:
            self.stdout.write("Nenhuma definição de workflow encontrada.")
