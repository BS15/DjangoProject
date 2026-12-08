"""Catálogo de blocos do motor: guardas, condições, efeitos, guardas obrigatórias e marcos.

Guardas, condições e efeitos são funções Python comuns, registradas por nome. A definição YAML
apenas as referencia com parâmetros: ``- todos_verdadeiros: {relacao: notas_fiscais, campo: atestada}``.

Assinaturas:

* guarda:   ``fn(obj, **params) -> list[str]``   (mensagens de bloqueio; vazia = liberado). Uma guarda
  que declara o parâmetro ``usuario`` recebe quem está executando (``None`` quando ``verificar`` é
  chamado sem usuário, ex.: para explicar bloqueios numa tela).
* condição: ``fn(obj, **params) -> bool``        (filtra disponibilidade, não gera mensagem)
* efeito:   ``fn(obj, *, contexto, **params) -> None``  (roda após a mudança de estado)

Os parâmetros declarados na definição são validados contra a assinatura no carregamento,
portanto um parâmetro com nome errado derruba a aplicação no startup, não em produção.
"""

from __future__ import annotations

import inspect
from collections.abc import Callable
from dataclasses import dataclass, field

_RESERVADOS = {"obj", "contexto", "usuario"}


@dataclass(frozen=True)
class Bloco:
    """Função registrada no catálogo."""

    tipo: str  # "guarda" | "condicao" | "efeito"
    nome: str
    funcao: Callable
    descricao: str = ""

    @property
    def recebe_usuario(self) -> bool:
        return "usuario" in inspect.signature(self.funcao).parameters

    def validar_parametros(self, params: dict) -> list[str]:
        """Confere se ``params`` casam com a assinatura (nomes e obrigatórios)."""
        assinatura = inspect.signature(self.funcao)
        aceitos = {
            n: p for n, p in assinatura.parameters.items()
            if n not in _RESERVADOS and p.kind in (p.KEYWORD_ONLY, p.POSITIONAL_OR_KEYWORD)
        }
        aceita_qualquer = any(p.kind is p.VAR_KEYWORD for p in assinatura.parameters.values())
        erros = []
        if not aceita_qualquer:
            for nome in params:
                if nome not in aceitos:
                    erros.append(
                        f"{self.tipo} '{self.nome}': parâmetro desconhecido '{nome}' "
                        f"(aceitos: {', '.join(sorted(aceitos)) or 'nenhum'})"
                    )
        for nome, p in aceitos.items():
            if p.default is inspect.Parameter.empty and nome not in params:
                erros.append(f"{self.tipo} '{self.nome}': parâmetro obrigatório '{nome}' ausente")
        return erros


@dataclass
class _Catalogo:
    guardas: dict[str, Bloco] = field(default_factory=dict)
    condicoes: dict[str, Bloco] = field(default_factory=dict)
    efeitos: dict[str, Bloco] = field(default_factory=dict)
    # workflow -> lista de funções fn(obj, transicao, destino: Estado) -> list[str]
    obrigatorias: dict[str, list[Callable]] = field(default_factory=dict)
    # workflow -> {marco: [marcos que precisam ter ocorrido antes]}
    precedencia_marcos: dict[str, dict[str, list[str]]] = field(default_factory=dict)
    # workflow -> marcos que precisam existir em toda definição
    marcos_obrigatorios: dict[str, set[str]] = field(default_factory=dict)
    # workflow -> ações e rotas de painel que telas especializadas usam (só avisos no check:
    # sem elas a tela especializada fica indisponível e as telas genéricas seguem funcionando)
    acoes_usadas: dict[str, set[str]] = field(default_factory=dict)
    rotas_usadas: dict[str, set[str]] = field(default_factory=dict)


CATALOGO = _Catalogo()


def _registrar(colecao: dict, tipo: str, nome: str, descricao: str):
    def decorador(fn: Callable) -> Callable:
        existente = colecao.get(nome)
        if existente is not None and existente.funcao is not fn:
            raise ValueError(f"{tipo} '{nome}' já registrada por {existente.funcao.__module__}")
        colecao[nome] = Bloco(tipo, nome, fn, descricao or (fn.__doc__ or "").strip().split("\n")[0])
        return fn
    return decorador


def guarda(nome: str, descricao: str = ""):
    """Registra uma guarda: ``fn(obj, **params) -> list[str]``."""
    return _registrar(CATALOGO.guardas, "guarda", nome, descricao)


def condicao(nome: str, descricao: str = ""):
    """Registra uma condição: ``fn(obj, **params) -> bool``."""
    return _registrar(CATALOGO.condicoes, "condicao", nome, descricao)


def efeito(nome: str, descricao: str = ""):
    """Registra um efeito: ``fn(obj, *, contexto, **params) -> None``."""
    return _registrar(CATALOGO.efeitos, "efeito", nome, descricao)


def guarda_obrigatoria(workflow: str):
    """Registra uma guarda aplicada sempre pelo motor, que nenhuma definição/overlay remove.

    Assinatura: ``fn(obj, transicao: Transicao, destino: Estado) -> list[str]``. A própria
    função decide em quais transições atua (normalmente pelo marco ou selo do destino).
    """
    def decorador(fn: Callable) -> Callable:
        lista = CATALOGO.obrigatorias.setdefault(workflow, [])
        if fn not in lista:
            lista.append(fn)
        return fn
    return decorador


def registrar_marcos(workflow: str, *, obrigatorios: set[str] | None = None,
                     precedencia: dict[str, list[str]] | None = None) -> None:
    """Declara, em código, os marcos legais de um workflow (ADR-0004).

    ``precedencia={"liquidado": ["empenhado"]}`` significa: nenhum caminho do estado inicial até um
    estado com marco ``liquidado`` pode evitar todos os estados com marco ``empenhado``.
    """
    if obrigatorios:
        CATALOGO.marcos_obrigatorios.setdefault(workflow, set()).update(obrigatorios)
    if precedencia:
        atual = CATALOGO.precedencia_marcos.setdefault(workflow, {})
        for marco, anteriores in precedencia.items():
            atual.setdefault(marco, [])
            for m in anteriores:
                if m not in atual[marco]:
                    atual[marco].append(m)


def registrar_uso(workflow: str, *, acoes: set[str] | None = None, rotas: set[str] | None = None) -> None:
    """Declara as ações (``acao:`` das transições) e as rotas de painel que o código usa.

    O system check avisa (``workflow.W001``/``W002``) quando a definição vigente não as tem: a tela
    especializada correspondente fica "não configurada nesta instalação" em vez de quebrar.
    """
    CATALOGO.acoes_usadas.setdefault(workflow, set()).update(acoes or ())
    CATALOGO.rotas_usadas.setdefault(workflow, set()).update(rotas or ())
