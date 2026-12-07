"""Especificação declarativa de listagens: colunas, filtros rápidos, ações e seleção em lote.

A especificação descreve *o que* a tabela mostra; os partials de ``commons/templates/ui/lista/``
decidem *como*. Usada pelas tags de ``commons/templatetags/ui_listas.py``::

    {% load ui_listas %}
    {% block table_headers %}{% lista_cabecalho spec lote="conferencia" %}{% endblock %}
    {% block table_rows %}{% lista_linhas spec processos lote="conferencia" %}{% endblock %}

Tipos de coluna (catálogo fechado; um tipo novo é um ramo em ``ui/lista/_celula.html``):

``id``       ``#<valor>`` em destaque discreto;
``texto``    valor como texto (``vazio`` quando ausente);
``data``     data em ``dd/mm/aaaa``;
``moeda``    valor em reais (``R$ 1.234,56``);
``status``   badge de status (``{% status_badge %}``);
``template`` inclui ``Coluna.template`` com ``item`` no contexto, para células sob medida.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

TIPOS_COLUNA = ("id", "texto", "data", "moeda", "status", "template")


@dataclass(frozen=True)
class Coluna:
    """Coluna da tabela. ``campo`` aceita caminho pontuado (``credor.nome``)."""

    campo: str
    rotulo: str
    tipo: str = "texto"
    ordenar_por: str | None = None
    """Campo do ORM usado na ordenação por clique; ``None`` desliga a ordenação desta coluna."""
    classe: str = ""
    vazio: str = "-"
    template: str = ""
    truncar: int = 0
    """Corta textos longos em ``truncar`` caracteres (tipo ``texto``); 0 desliga."""
    chave: str = ""
    """Nome do parâmetro ``?ordem=`` desta coluna; padrão: ``campo`` com ``.`` trocado por ``__``."""

    def __post_init__(self):
        if self.tipo not in TIPOS_COLUNA:
            raise ValueError(f"Coluna '{self.campo}': tipo '{self.tipo}' inválido; use um de {TIPOS_COLUNA}.")
        if self.tipo == "template" and not self.template:
            raise ValueError(f"Coluna '{self.campo}': tipo 'template' exige o parâmetro template.")

    @property
    def classe_cabecalho(self) -> str:
        """Só alinhamento e espaçamento passam ao ``<th>``: cores e pesos são da célula."""
        prefixos = ("text-start", "text-center", "text-end", "text-nowrap", "ps-", "pe-", "px-")
        return " ".join(c for c in self.classe.split() if c.startswith(prefixos))

    @property
    def ordenavel(self) -> bool:
        return bool(self.ordenar_por)

    @property
    def chave_ordem(self) -> str:
        return self.chave or self.campo.replace(".", "__")


@dataclass(frozen=True)
class FiltroRapido:
    """Botão de filtro pré-definido (``?<param>=<valor>``)."""

    valor: str
    rotulo: str
    cor: str = "secondary"


@dataclass(frozen=True)
class AcaoLinha:
    """Botão por linha que leva a uma URL nomeada com o ``pk`` do item."""

    rotulo: str
    url_name: str
    icone: str = ""
    classe: str = "btn-outline-primary"
    kwarg: str = "pk"
    so_com_permissao: bool = True
    """Quando ``True``, só aparece se a tag receber ``pode_interagir=True``."""


@dataclass(frozen=True)
class Bloqueio:
    """Motivo para um item não poder ser selecionado em lote (ícone + dica)."""

    icone: str
    titulo: str


@dataclass(frozen=True)
class ListaSpec:
    """Especificação completa de uma listagem."""

    nome: str
    colunas: tuple[Coluna, ...]
    acoes: tuple[AcaoLinha, ...] = ()
    acoes_template: str = ""
    """Partial adicional renderizado na célula de ações (recebe ``item``)."""
    filtros_rapidos: tuple[FiltroRapido, ...] = ()
    param_filtro: str = "filtro"
    vazio: str = "Nenhum registro encontrado."
    nome_lote: str = "selecionados"
    """Nome do campo enviado pelos checkboxes de seleção em lote."""
    bloqueio_lote: Callable[[object], Bloqueio | None] | None = field(default=None, compare=False)
    """Retorna um ``Bloqueio`` quando o item não pode ser selecionado; ``None`` quando pode."""

    @property
    def campos_ordenacao(self) -> dict[str, str]:
        """Mapa ``coluna → campo do ORM`` para ``resolver_parametros_ordenacao``/``render_filtered_list``."""
        return {c.chave_ordem: c.ordenar_por for c in self.colunas if c.ordenavel}

    @property
    def tem_acoes(self) -> bool:
        return bool(self.acoes or self.acoes_template)
