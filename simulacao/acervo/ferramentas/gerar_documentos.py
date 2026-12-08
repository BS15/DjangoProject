"""Gera os PDFs do acervo em acervo/documentos/ (a partir da raiz do repositório).

    python simulacao/acervo/ferramentas/gerar_documentos.py

O código fica em simulacao/documentos.py; a simulação gera os PDFs em memória e não precisa deste passo.
"""

import sys
from pathlib import Path

RAIZ_REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(RAIZ_REPO))

from simulacao.documentos import main

if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1])
