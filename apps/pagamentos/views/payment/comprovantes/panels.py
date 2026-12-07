"""Painel GET de comprovantes de pagamento."""

import json

from django.contrib.auth.decorators import permission_required
from django.shortcuts import render

from apps.pagamentos.domain_models import Processo
from commons.ui.fluxo import PROCESSO_PAGAMENTO, filtro_painel


@permission_required("pagamentos.operador_contas_a_pagar", raise_exception=True)
def painel_comprovantes_view(request):
    processos_lancados = Processo.objects.filter(
        filtro_painel(PROCESSO_PAGAMENTO, "comprovantes")
    ).select_related("credor").order_by("credor__nome", "id")

    processos_list = []
    for processo in processos_lancados:
        processos_list.append(
            {
                "id": processo.id,
                "credor_nome": processo.credor.nome if processo.credor else "Sem Credor",
                "valor_liquido": str(processo.valor_liquido or "0.00"),
                "n_nota_empenho": processo.n_nota_empenho or "S/N",
            }
        )

    context = {"processos_json": json.dumps(processos_list)}
    return render(request, "fiscal/painel_comprovantes.html", context)


__all__ = ["painel_comprovantes_view"]
