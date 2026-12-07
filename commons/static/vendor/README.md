# Bibliotecas de terceiros (vendored)

Servidas de `static/`, sem CDN, para funcionar em rede interna.

| Biblioteca | Versão | Licença | Origem | Uso |
|---|---|---|---|---|
| SortableJS | 1.15.7 | MIT | npm `sortablejs` (`Sortable.min.js`) | Reordenação por arrastar (editor de documentos) |
| htmx | 2.0.11 | 0BSD | npm `htmx.org` (`dist/htmx.min.js`) | Trocas parciais de HTML (paginação, filtros, abas) |
| pdf.js | 6.5.438 | Apache-2.0 | npm `pdfjs-dist` (`build/pdf.min.mjs`, `build/pdf.worker.min.mjs`) | Miniaturas da 1ª página no editor de documentos (carregado sob demanda por `js/ui/miniaturas.js`) |

Para atualizar: baixar o tarball do npm, copiar o arquivo minificado e o `LICENSE`, atualizar esta
tabela.
