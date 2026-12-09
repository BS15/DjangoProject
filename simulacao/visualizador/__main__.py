"""python -m simulacao.visualizador --json PASTA_DA_RODADA [--acervo DIR] [--planta ARQ]

Imprime a linha do tempo normalizada de uma rodada (``PLANO.md``, seção 1.5). O servidor do visualizador
entra numa entrega seguinte.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .artefatos import de_pasta
from .normalizar import carregar_acervo, carregar_planta, normalizar


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m simulacao.visualizador",
                                     description="Visualizador de rodadas da simulação.")
    parser.add_argument("--json", metavar="PASTA", required=True,
                        help="Pasta da rodada (simulacao/saidas/<data-hora>): imprime a linha do tempo em JSON.")
    parser.add_argument("--acervo", help="Raiz do acervo (padrão: simulacao/acervo).")
    parser.add_argument("--planta", help="Planta do escritório (padrão: simulacao/visualizador/planta.json).")
    parser.add_argument("--resumo", action="store_true", help="Imprime só contagens, não a linha do tempo.")
    args = parser.parse_args(argv)

    pasta = Path(args.json)
    if not pasta.is_dir():
        parser.error(f"pasta inexistente: {pasta}")
    linha = normalizar(de_pasta(pasta), acervo=carregar_acervo(args.acervo), planta=carregar_planta(args.planta))
    if args.resumo:
        from collections import Counter

        saida = {"rodada": linha["rodada"] | {"dias_uteis": len(linha["rodada"]["dias_uteis"])},
                 "batidas": len(linha["batidas"]),
                 "por_tipo": dict(Counter(b["tipo"] for b in linha["batidas"])),
                 "por_categoria": dict(Counter(b["categoria"] for b in linha["batidas"])),
                 "entregas_entre_mesas": sum(1 for b in linha["batidas"] if b["entrega"])}
    else:
        saida = linha
    json.dump(saida, sys.stdout, ensure_ascii=False, indent=1, default=str)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
