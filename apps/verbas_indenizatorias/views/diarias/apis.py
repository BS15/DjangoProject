"""APIs JSON do domínio de diárias indenizatórias."""

from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import JsonResponse

from apps.cadastros.models import Credor
from apps.verbas_indenizatorias.models import (
    Diaria,
    Tabela_Valores_Unitarios_Verbas_Indenizatorias,
)


@login_required  # usado no formulário de solicitação, aberto a qualquer funcionário
def api_valor_unitario_diaria(request, beneficiario_id):
    """Retorna valor unitário de diária para o cargo/função do beneficiário."""
    try:
        credor = Credor.objects.select_related('cargo_funcao').get(id=beneficiario_id)

        if not credor.cargo_funcao_id:
            return JsonResponse({'sucesso': False, 'erro': 'Beneficiario sem cargo/funcao definido', 'valor_unitario': None})

        valor_unitario = Tabela_Valores_Unitarios_Verbas_Indenizatorias.get_valor_para_cargo_diaria(credor.cargo_funcao)

        if valor_unitario is not None:
            return JsonResponse(
                {
                    'sucesso': True,
                    'valor_unitario': str(valor_unitario),
                    'cargo_funcao': str(credor.cargo_funcao),
                }
            )
        return JsonResponse(
            {
                'sucesso': False,
                'erro': 'Nenhum valor unitario cadastrado para este cargo/funcao',
                'valor_unitario': None,
            }
        )
    except Credor.DoesNotExist:
        return JsonResponse({'sucesso': False, 'erro': 'Beneficiario nao encontrado', 'valor_unitario': None})


@login_required  # usado no formulário de solicitação, aberto a qualquer funcionário
def api_diarias_iniciais_por_beneficiario(request, beneficiario_id):
    """Retorna diárias iniciais de um beneficiário para uso em complementações."""
    diarias = Diaria.objects.filter(
        beneficiario_id=beneficiario_id,
        tipo_solicitacao='INICIAL',
    ).order_by('-data_solicitacao', '-id')
    # Fora do backoffice, só as diárias que o usuário pode ver (cadastrou, é beneficiário ou proponente).
    if not request.user.has_perm('verbas_indenizatorias.pode_gerenciar_diarias'):
        diarias = diarias.filter(
            Q(criado_por=request.user) | Q(beneficiario__usuario=request.user) | Q(proponente=request.user)
        )

    return JsonResponse(
        {
            'sucesso': True,
            'diarias': [
                {
                    'id': d.id,
                    'label': f"Diária #{d.id} - {d.data_saida:%d/%m/%Y} a {d.data_retorno:%d/%m/%Y}",
                }
                for d in diarias
            ],
        }
    )
