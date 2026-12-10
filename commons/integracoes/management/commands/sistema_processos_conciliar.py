"""Cron diário: relatório de conciliação GeCap × sistema de processos (saída diferente de 0 se divergir)."""

from django.core.management.base import BaseCommand

from commons.integracoes.conciliacao import conciliar


class Command(BaseCommand):
    help = "Confere a correspondência 1:1 entre os processos do GeCap e do sistema de processos."

    def handle(self, *args, **options):
        itens = conciliar()
        for item in itens:
            self.stdout.write(f"[{item.categoria}] {item.referencia}: {item.descricao}")
        self.stdout.write(f"{len(itens)} divergência(s).")
        if itens:
            raise SystemExit(1)
