"""Gera diagrama Mermaid (stateDiagram-v2) de um workflow a partir da definição real."""

import re

from django.core.management.base import BaseCommand

from commons.workflow.api import get_workflow
from commons.workflow.definicao import TODOS


def _id(codigo: str) -> str:
    return re.sub(r"\W", "_", codigo)


def mermaid(definicao) -> str:
    linhas = ["stateDiagram-v2"]
    for e in definicao.estados.values():
        extras = [x for x in (f"marco: {e.marco}" if e.marco else "", "selado" if e.selado else "") if x]
        rotulo = e.rotulo + (f" ({', '.join(extras)})" if extras else "")
        linhas.append(f'    {_id(e.codigo)} : {rotulo}')
    linhas.append(f"    [*] --> {_id(definicao.estado_inicial.codigo)}")
    for t in definicao.transicoes.values():
        origens = definicao.estados.keys() if TODOS in t.origens else t.origens
        for o in origens:
            if o == t.destino or definicao.estados[o].final:
                continue
            linhas.append(f"    {_id(o)} --> {_id(t.destino)} : {t.rotulo} [{t.papel}]")
    for e in definicao.estados.values():
        if e.final:
            linhas.append(f"    {_id(e.codigo)} --> [*]")
    return "\n".join(linhas)


class Command(BaseCommand):
    help = "Imprime o diagrama Mermaid de um workflow (versão vigente ou --versao)."

    def add_arguments(self, parser):
        parser.add_argument("workflow")
        parser.add_argument("--versao", default=None)

    def handle(self, *args, **options):
        wf = get_workflow(options["workflow"], options["versao"])
        self.stdout.write(mermaid(wf.definicao))
