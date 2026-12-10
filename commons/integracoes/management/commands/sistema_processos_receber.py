"""Cron: busca demandas novas e reenvios, e consulta os pareceres enviados para assinatura."""

from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Busca demandas no sistema de processos e consulta pareceres assinados."

    def handle(self, *args, **options):
        from apps.demandas.integracao_sistema_processos import receber_demandas
        from apps.pagamentos.integracao_sistema_processos import verificar_pareceres

        demandas = receber_demandas()
        pareceres = verificar_pareceres()
        self.stdout.write(f"Demandas: {demandas['nova']} nova(s), {demandas['reenvio']} reenvio(s), "
                          f"{demandas['erro']} com erro · Pareceres assinados: {pareceres['assinados']}")
