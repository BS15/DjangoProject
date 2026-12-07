"""System checks: definições inválidas impedem a aplicação de subir; usos ausentes geram aviso."""

from django.core import checks


@checks.register("workflow")
def verificar_definicoes(app_configs=None, **kwargs):
    from .carregador import carregar
    from .registro import CATALOGO

    repo, falhas = carregar()
    mensagens = [
        checks.Error(
            f"Workflow '{falha.workflow}' inválido.",
            hint="\n".join(falha.erros),
            obj=falha.workflow,
            id="workflow.E001",
        )
        for falha in falhas
    ]
    for nome, versao in repo.vigentes.items():
        defn = repo.obter(nome, versao)
        acoes = {t.acao for t in defn.transicoes.values()}
        faltando = sorted(CATALOGO.acoes_usadas.get(nome, set()) - acoes)
        if faltando:
            mensagens.append(checks.Warning(
                f"Workflow '{nome}@{versao}' não tem as ações {', '.join(faltando)}.",
                hint="As telas especializadas que as usam respondem 'não configurada'; use 'acao:' "
                     "na transição para ligar uma transição renomeada à tela.",
                obj=nome, id="workflow.W001",
            ))
        rotas = {p.url for p in defn.paineis.values()}
        faltando = sorted(CATALOGO.rotas_usadas.get(nome, set()) - rotas)
        if faltando:
            mensagens.append(checks.Warning(
                f"Workflow '{nome}@{versao}' não tem painel para as telas {', '.join(faltando)}.",
                hint="Essas telas ficam indisponíveis; os painéis sem 'url' usam a tela genérica.",
                obj=nome, id="workflow.W002",
            ))
    return mensagens
