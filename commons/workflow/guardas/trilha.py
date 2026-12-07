"""Guardas sobre a trilha de transições do próprio registro (``TransicaoRegistro``).

Servem para etapas "paralelas" modeladas como auto-transições: cada parecer é uma transição
``em_analise → em_analise`` e a conclusão exige que todos tenham sido registrados.
"""

from ..registro import guarda


def _registros_desde_entrada(obj):
    """Transições do objeto desde a última vez em que ele ENTROU no estado atual."""
    from ..models import TransicaoRegistro

    registros = list(TransicaoRegistro.do_objeto(obj).order_by("criado_em", "id"))
    inicio = 0
    for i, r in enumerate(registros):
        if r.estado_destino == obj.estado and r.estado_origem != obj.estado:
            inicio = i
    return registros[inicio:]


@guarda("transicao_registrada", "Exige que as transições informadas tenham ocorrido desde a entrada no estado atual.")
def transicao_registrada(obj, *, transicoes: list, mensagem: str = ""):
    feitas = {r.transicao for r in _registros_desde_entrada(obj)}
    faltando = [t for t in transicoes if t not in feitas]
    if not faltando:
        return []
    return [mensagem or f"Pendente(s) nesta etapa: {', '.join(faltando)}."]
