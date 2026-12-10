"""Cron: envia os pendentes e repete os que falharam (espera crescente)."""

from django.core.management.base import BaseCommand

from commons.integracoes.fila import enviar_pendentes


class Command(BaseCommand):
    help = "Envia ao sistema de processos os envios pendentes e repete os que falharam."

    def handle(self, *args, **options):
        resultado = enviar_pendentes()
        self.stdout.write(f"Enviados: {resultado['enviados']} · com erro: {resultado['erros']}")
