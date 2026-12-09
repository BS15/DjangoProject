"""python -m simulacao.visualizador [--porta 8765] [--host 127.0.0.1] [--pasta DIR]... [--acervo DIR] [--planta ARQ]
python -m simulacao.visualizador --json PASTA_DA_RODADA [--resumo]

Sem ``--json``: sobe o servidor do visualizador (``servidor.py``) e lista as rodadas de ``simulacao/saidas/``
e das pastas dadas em ``--pasta``. Com ``--json``: imprime a linha do tempo normalizada de uma rodada
(``PLANO.md``, seção 1.5).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .artefatos import de_pasta
from .normalizar import carregar_acervo, carregar_planta, normalizar

SAIDAS_PADRAO = Path(__file__).resolve().parent.parent / "saidas"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m simulacao.visualizador",
                                     description="Visualizador de rodadas da simulação.")
    parser.add_argument("--json", metavar="PASTA",
                        help="Pasta da rodada (simulacao/saidas/<data-hora>): imprime a linha do tempo em JSON.")
    parser.add_argument("--pasta", action="append", default=[],
                        help="Pasta com rodadas (subpastas), além de simulacao/saidas. Pode repetir.")
    parser.add_argument("--porta", type=int, default=8765, help="Porta do servidor (padrão: 8765).")
    parser.add_argument("--host", default="127.0.0.1", help="Endereço do servidor (padrão: 127.0.0.1).")
    parser.add_argument("--acervo", help="Raiz do acervo (padrão: simulacao/acervo).")
    parser.add_argument("--planta", help="Planta do escritório (padrão: simulacao/visualizador/planta.json).")
    parser.add_argument("--resumo", action="store_true", help="Imprime só contagens, não a linha do tempo.")
    args = parser.parse_args(argv)
    if not args.json:
        return servir(args)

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


def servir(args) -> int:
    from .servidor import Configuracao, criar_servidor

    pastas = [SAIDAS_PADRAO] + [Path(p).resolve() for p in args.pasta]
    config = Configuracao(pastas=pastas, acervo=carregar_acervo(args.acervo), planta=carregar_planta(args.planta))
    servidor = criar_servidor(config, args.host, args.porta)
    host, porta = servidor.server_address[:2]
    print(f"Visualizador de rodadas em http://{'localhost' if host == '127.0.0.1' else host}:{porta}/")
    print(f"{len(config.rodadas())} rodada(s) em: " + ", ".join(str(p) for p in pastas))
    print("Ctrl+C para sair.")
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        servidor.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
