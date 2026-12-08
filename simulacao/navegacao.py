"""Sessão de um usuário no GeCap, como o navegador faria, sem servidor.

Cada agente tem uma ``Sessao``: um ``django.test.Client`` logado com ``force_login`` que faz os
mesmos GET/POST que as telas. As permissões, validações e mensagens são as do próprio sistema.
"""

from __future__ import annotations

import json
import traceback
from dataclasses import dataclass, field
from html.parser import HTMLParser

from django.test import Client
from django.utils import timezone


@dataclass
class Resposta:
    status: int = 0
    url_final: str = ""
    location: str = ""
    mensagens: list[tuple[str, str]] = field(default_factory=list)  # (nível, texto)
    json: dict | None = None
    erro_servidor: str = ""  # traceback resumido de uma exceção não tratada (500)
    sem_tela: str = ""  # a ação não está disponível na interface

    @property
    def ok(self) -> bool:
        return not self.erro_servidor and not self.sem_tela and self.status < 400 and not self.erros

    @property
    def so_avisos(self) -> bool:
        """A tela respondeu só com aviso (warning), sem erro: a ação pode ter valido (ex.: "Reembolso cancelado")."""
        return (not self.erro_servidor and not self.sem_tela and self.status < 400
                and any(n == "warning" for n, _ in self.mensagens) and not any(n == "error" for n, _ in self.mensagens)
                and not (self.json and (self.json.get("status") in ("error", "blocked")
                                        or self.json.get("sucesso") is False)))

    @property
    def erros(self) -> list[str]:
        textos = [t for nivel, t in self.mensagens if nivel in ("error", "warning")]
        if self.json and (self.json.get("status") in ("error", "blocked") or self.json.get("sucesso") is False):
            textos.append(str(self.json.get("message") or self.json.get("erro") or self.json.get("error") or self.json))
        return textos

    def resumo(self) -> str:
        if self.erro_servidor:
            return f"ERRO DE SERVIDOR: {self.erro_servidor.splitlines()[-1] if self.erro_servidor else ''}"
        if self.sem_tela:
            return f"SEM TELA: {self.sem_tela}"
        partes = [f"HTTP {self.status}"]
        partes += [f"[{n}] {t}" for n, t in self.mensagens]
        if self.json is not None and not self.mensagens:
            partes.append(json.dumps(self.json, ensure_ascii=False)[:300])
        return " | ".join(partes)


class _ColetorDeFormularios(HTMLParser):
    """Coleta os <form> de uma página: action, campos ocultos e botões nomeados."""

    def __init__(self):
        super().__init__()
        self.formularios: list[dict] = []
        self._atual: dict | None = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "form":
            self._atual = {"action": (attrs.get("action") or "").strip(), "ocultos": {}, "botoes": []}
            self.formularios.append(self._atual)
        elif self._atual is not None and tag == "input" and attrs.get("type") == "hidden" and attrs.get("name"):
            if attrs["name"] != "csrfmiddlewaretoken":
                # Campo oculto repetido (ex.: um retencao_ids por item da revisão): o navegador envia todos.
                nome, valor = attrs["name"], attrs.get("value", "")
                atual = self._atual["ocultos"].get(nome)
                if atual is None:
                    self._atual["ocultos"][nome] = valor
                else:
                    self._atual["ocultos"][nome] = [*(atual if isinstance(atual, list) else [atual]), valor]
        elif self._atual is not None and tag in ("button", "input") and attrs.get("formaction"):
            # Botão que envia o mesmo formulário para outra ação (ex.: "Encerrar Prestação").
            self.formularios.append({"action": attrs["formaction"].strip(), "ocultos": self._atual["ocultos"],
                                     "botoes": self._atual["botoes"]})
        elif self._atual is not None and tag == "button" and attrs.get("name"):
            self._atual["botoes"].append((attrs["name"], attrs.get("value", "")))

    def handle_endtag(self, tag):
        if tag == "form":
            self._atual = None


def _mensagens(resposta) -> list[tuple[str, str]]:
    contexto = getattr(resposta, "context", None)
    if not contexto:
        return []
    saida = []
    try:
        saida = [(m.level_tag or "info", str(m)) for m in contexto["messages"]]
    except KeyError:
        pass
    # Formulário devolvido com erros: a tela mostra cada erro junto do campo; o relatório também.
    try:
        form = contexto["form"]
    except KeyError:
        form = None
    erros = getattr(form, "errors", None) if form is not None and hasattr(form, "is_bound") else None
    if erros:
        for campo, lista in erros.items():
            rotulo = form.fields[campo].label if campo in form.fields else "formulário"
            saida.extend(("error", f"campo {rotulo}: {msg}") for msg in lista)
    return saida


class Sessao:
    def __init__(self, usuario):
        self.usuario = usuario
        self.client = Client()
        self.client.force_login(usuario)
        self._dia_do_login = timezone.localdate()

    def _manter_login(self):
        # O relógio da simulação avança dias; renova o login a cada dia para a sessão não vencer
        # (o login renovado mantém os dados guardados na sessão).
        hoje = timezone.localdate()
        if hoje != self._dia_do_login:
            self.client.force_login(self.usuario)
            self._dia_do_login = hoje

    def _chamar(self, metodo, url, **kwargs) -> Resposta:
        self._manter_login()
        try:
            r = getattr(self.client, metodo)(url, **kwargs)
        except Exception as exc:  # noqa: BLE001 — um 500 é achado, não deve parar a simulação
            linhas = traceback.format_exception(exc)
            return Resposta(status=500, url_final=url, erro_servidor="".join(linhas[-6:]))
        resposta = Resposta(status=r.status_code, location=r.get("Location", ""), mensagens=_mensagens(r))
        cadeia = getattr(r, "redirect_chain", None)
        resposta.url_final = cadeia[-1][0] if cadeia else url
        if r.get("Content-Type", "").startswith("application/json"):
            try:
                resposta.json = r.json()
            except ValueError:
                resposta.json = None
        resposta._html = r.content.decode(errors="replace") if "html" in r.get("Content-Type", "") else ""
        # Download (ex.: lote da EFD-Reinf em zip): os bytes ficam para quem pediu.
        resposta.conteudo = r.content if not resposta._html and resposta.json is None else b""
        resposta.content_type = r.get("Content-Type", "")
        return resposta

    def get(self, url, **kwargs) -> Resposta:
        return self._chamar("get", url, **kwargs)

    def post(self, url, dados=None, *, seguir=True, **kwargs) -> Resposta:
        return self._chamar("post", url, data=dados or {}, follow=seguir, **kwargs)

    def post_json(self, url, corpo: dict) -> Resposta:
        return self._chamar("post", url, data=json.dumps(corpo), content_type="application/json")

    def submeter(self, pagina: str, action: str, dados: dict | None = None, *, seguir=True) -> Resposta:
        """Abre ``pagina``, acha o formulário que posta em ``action`` e o envia como o navegador.

        Se a página não tiver o formulário, a ação não está ao alcance do usuário pela interface.
        """
        tela = self.get(pagina, follow=True)
        if tela.status != 200:
            tela.sem_tela = f"a tela {pagina} respondeu HTTP {tela.status}"
            return tela
        coletor = _ColetorDeFormularios()
        coletor.feed(getattr(tela, "_html", ""))
        formulario = next((f for f in coletor.formularios if (f["action"] or pagina) == action), None)
        if formulario is None:
            return Resposta(status=200, url_final=pagina, sem_tela=f"{pagina} não oferece o formulário de {action}")
        corpo = dict(formulario["ocultos"])
        corpo.update(dados or {})
        return self.post(action, corpo, seguir=seguir)
