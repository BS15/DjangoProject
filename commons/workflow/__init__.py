"""Motor de workflow configurável do GeCap.

API pública (importar de ``commons.workflow.api`` para não carregar modelos antes do registry):

    from commons.workflow.api import get_workflow
    wf = get_workflow(processo)
    wf.transicoes_disponiveis(processo, request.user)
    wf.verificar(processo, "autorizar")
    wf.executar(processo, "autorizar", request.user)

Desenho e decisões: ``docs/arquitetura/plano_reestruturacao_workflow.md`` e ADRs 0001–0004.
"""
