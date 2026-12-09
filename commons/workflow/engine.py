"""Motor: o único lugar do sistema que muda o estado de uma entidade com workflow."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation

from django.db import transaction

from .definicao import CampoFormulario, Definicao, Estado, Referencia, Transicao
from .excecoes import TransicaoBloqueada
from .registro import CATALOGO

logger = logging.getLogger(__name__)


@dataclass
class Contexto:
    """Informação entregue aos efeitos."""

    workflow: Workflow
    transicao: Transicao
    origem: str
    destino: Estado
    usuario: object | None
    justificativa: str = ""
    dados: dict = field(default_factory=dict)
    registro: object | None = None  # TransicaoRegistro criado


@dataclass
class ResultadoLote:
    """Resultado de ``executar_lote``: quem avançou e por que os demais foram recusados."""

    executados: list = field(default_factory=list)
    recusados: dict = field(default_factory=dict)  # pk -> [mensagens]


class Workflow:
    """Fachada de uma ``Definicao`` sobre objetos Django que herdam ``ObjetoComWorkflow``."""

    def __init__(self, definicao: Definicao):
        self.definicao = definicao

    @property
    def nome(self) -> str:
        return self.definicao.nome

    # ------------------------------------------------------------------ leitura
    def estado(self, obj) -> Estado:
        """Estado atual do objeto, segundo a definição."""
        try:
            return self.definicao.estados[obj.estado]
        except KeyError:
            msg = f"Estado '{obj.estado or '(vazio)'}' não existe no workflow {self.nome}@{self.definicao.versao}."
            raise TransicaoBloqueada([msg]) from None

    def usuario_tem_papel(self, usuario, papel: str) -> bool:
        """Superusuário tem todos os papéis (salvo ``WORKFLOW_SUPERUSUARIO_TEM_PAPEIS=False``); demais
        por grupo ou permissão mapeados."""
        from django.conf import settings

        if usuario is None or not getattr(usuario, "is_authenticated", False):
            return False
        if getattr(usuario, "is_superuser", False) and getattr(settings, "WORKFLOW_SUPERUSUARIO_TEM_PAPEIS", True):
            return True
        p = self.definicao.papeis.get(papel)
        if p is None:
            return False
        if p.qualquer_usuario:
            return True
        if p.grupos and usuario.groups.filter(name__in=p.grupos).exists():
            return True
        if getattr(usuario, "is_superuser", False):
            # has_perm é sempre True para superusuário: conta só o que foi concedido de fato.
            return bool(set(p.permissoes) & _permissoes_concedidas(usuario))
        return any(usuario.has_perm(perm) for perm in p.permissoes)

    def _condicoes_ok(self, obj, refs: tuple[Referencia, ...]) -> bool:
        return all(CATALOGO.condicoes[r.nome].funcao(obj, **r.params) for r in refs)

    def transicoes_disponiveis(self, obj, usuario) -> list[Transicao]:
        """Transições que o usuário poderia acionar agora (origem + papel + ``quando``).

        Não roda guardas: a tela mostra o botão e, via ``verificar``, explica o bloqueio.
        """
        return [
            t for t in self.definicao.transicoes_de(obj.estado)
            if not t.automatica and self.usuario_tem_papel(usuario, t.papel) and self._condicoes_ok(obj, t.quando)
        ]

    def verificar(self, obj, nome_transicao: str, usuario=None) -> list[str]:
        """Roda guardas obrigatórias e configuradas, sem executar. Lista vazia = liberado.

        ``usuario`` vai para as guardas que o declaram (ex.: segregação de funções).
        """
        transicao = self._transicao(nome_transicao, obj.estado)
        destino = self.definicao.estados[transicao.destino]
        erros = []
        for fn in CATALOGO.obrigatorias.get(self.nome, []):
            erros += fn(obj, transicao, destino) or []
        for ref in transicao.guardas:
            if ref.exceto_se and self._condicoes_ok(obj, ref.exceto_se):
                continue
            bloco = CATALOGO.guardas[ref.nome]
            extras = {"usuario": usuario} if bloco.recebe_usuario else {}
            erros += bloco.funcao(obj, **ref.params, **extras) or []
        return erros

    # ---------------------------------------------------------------- execução
    def _transicao(self, nome: str, estado: str | None = None) -> Transicao:
        """Transição pedida por ação (``acao:``, padrão = código) ou, na falta, pelo código.

        Telas e serviços chamam a transição pelo nome da ação; o YAML pode renomear o código, ou
        ter mais de uma transição com a mesma ação partindo de estados diferentes.
        """
        transicao = self.definicao.transicao_por_acao(nome, estado)
        if transicao is None and estado is not None:
            transicao = self.definicao.transicoes.get(nome) or self.definicao.transicao_por_acao(nome)
        if transicao is None:
            transicao = self.definicao.transicoes.get(nome)
        if transicao is None:
            raise TransicaoBloqueada(
                [f"A ação '{nome}' não está configurada no workflow {self.nome}@{self.definicao.versao}."]
            )
        return transicao

    def _validar_formulario(self, campos: tuple[CampoFormulario, ...], dados: dict) -> tuple[dict, list[str]]:
        limpos, erros = {}, []
        for campo in campos:
            valor = dados.get(campo.nome)
            vazio = valor in (None, "", [])
            if vazio:
                if campo.obrigatorio:
                    erros.append(f"Preencha o campo '{campo.rotulo or campo.nome}'.")
                continue
            if campo.tipo == "valor":
                try:
                    valor = str(Decimal(str(valor)))
                except InvalidOperation:
                    erros.append(f"'{campo.rotulo}' deve ser um valor numérico.")
                    continue
            elif campo.tipo == "data":
                try:
                    valor = date.fromisoformat(str(valor)).isoformat()
                except ValueError:
                    erros.append(f"'{campo.rotulo}' deve ser uma data (AAAA-MM-DD).")
                    continue
            elif campo.tipo == "booleano":
                valor = valor in (True, "true", "True", "1", "on", 1)
            elif campo.tipo == "escolha" and str(valor) not in campo.opcoes:
                erros.append(f"'{campo.rotulo}': opção inválida '{valor}'.")
                continue
            elif campo.tipo == "anexo":
                valor = str(valor)  # id/nome do documento anexado pela tela
            else:
                valor = str(valor)
            limpos[campo.nome] = valor
        desconhecidos = set(dados) - {c.nome for c in campos}
        if desconhecidos:
            erros.append(f"Campos não declarados no formulário: {', '.join(sorted(desconhecidos))}.")
        return limpos, erros

    def _checar_autorizacao(self, obj, transicao: Transicao, usuario) -> list[str]:
        if not transicao.parte_de(obj.estado):
            atual = self.definicao.estados.get(obj.estado)
            rotulo = atual.rotulo if atual else (obj.estado or "sem estado")
            return [f"Ação '{transicao.rotulo}' não permitida: o registro está em \"{rotulo}\"."]
        if not transicao.automatica and not self.usuario_tem_papel(usuario, transicao.papel):
            return [f"Usuário sem o papel '{transicao.papel}' exigido para '{transicao.rotulo}'."]
        if not self._condicoes_ok(obj, transicao.quando):
            return [f"Ação '{transicao.rotulo}' não se aplica a este registro."]
        return []

    def executar(self, obj, nome_transicao: str, usuario, *, justificativa: str = "", dados: dict | None = None,
                 automatica: bool = False):
        """Executa a transição de forma transacional. Levanta ``TransicaoBloqueada`` se recusada.

        Transição ``automatica: true`` só roda com ``automatica=True`` (chamada pelo sistema, em
        geral num efeito de outro fluxo): não confere papel, e ``usuario`` é quem disparou a
        cadeia. Uma transição comum nunca roda com ``automatica=True``.

        Ordem: lock → origem/papel/condição → justificativa/formulário → guardas obrigatórias e
        configuradas → grava estado + ``TransicaoRegistro`` → efeitos. Erro em efeito desfaz tudo.
        """
        from .models import TransicaoRegistro

        transicao = self._transicao(nome_transicao, obj.estado)
        if transicao.automatica != automatica:
            motivo = ("é automática: só o sistema a executa" if transicao.automatica
                      else "não é automática: exige um usuário com o papel")
            raise TransicaoBloqueada([f"Transição '{transicao.rotulo}' {motivo}."], transicao=transicao.codigo)
        with transaction.atomic():
            atual = type(obj)._default_manager.select_for_update().get(pk=obj.pk)
            erros = self._checar_autorizacao(atual, transicao, usuario)
            if erros:
                raise TransicaoBloqueada(erros, transicao=transicao.codigo)

            justificativa = (justificativa or "").strip()
            if transicao.exige_justificativa and not justificativa:
                raise TransicaoBloqueada(["Informe a justificativa."], transicao=transicao.codigo)
            dados_limpos, erros = self._validar_formulario(transicao.formulario, dados or {})
            if erros:
                raise TransicaoBloqueada(erros, transicao=transicao.codigo)

            erros = self.verificar(atual, transicao.codigo, usuario)
            if erros:
                raise TransicaoBloqueada(erros, transicao=transicao.codigo)

            origem = atual.estado
            destino = self.definicao.estados[transicao.destino]
            atual.estado = destino.codigo
            if getattr(usuario, "pk", None):
                atual._history_user = usuario  # autoria no histórico (django-simple-history)
            atual._transicao_em_curso = True
            try:
                atual.save(update_fields=["estado"])
            finally:
                atual._transicao_em_curso = False

            registro = TransicaoRegistro.objects.create(
                content_type=_content_type(atual), object_id=atual.pk, workflow=self.nome,
                workflow_versao=atual.workflow_versao or self.definicao.versao, transicao=transicao.codigo,
                estado_origem=origem, estado_destino=destino.codigo,
                usuario=usuario if getattr(usuario, "pk", None) else None, papel=transicao.papel or ("__automatica__" if transicao.automatica else ""),
                justificativa=justificativa, dados=dados_limpos,
            )
            contexto = Contexto(self, transicao, origem, destino, usuario, justificativa, dados_limpos, registro)
            for ref in transicao.efeitos:
                CATALOGO.efeitos[ref.nome].funcao(atual, contexto=contexto, **ref.params)

        logger.info("evento=transicao workflow=%s transicao=%s objeto=%s origem=%s destino=%s usuario=%s",
                    self.nome, transicao.codigo, atual.pk, origem, destino.codigo, getattr(usuario, "pk", None))
        obj.estado = atual.estado
        obj._estado_carregado = atual.estado
        return atual

    def executar_lote(self, objs, nome_transicao: str, usuario, **kwargs) -> ResultadoLote:
        """Executa item a item; falha de um não impede os demais (cada um tem sua transação)."""
        transicao = self._transicao(nome_transicao)
        resultado = ResultadoLote()
        if not transicao.em_lote:
            for obj in objs:
                resultado.recusados[obj.pk] = [f"'{transicao.rotulo}' não pode ser executada em lote."]
            return resultado
        for obj in objs:
            try:
                resultado.executados.append(self.executar(obj, nome_transicao, usuario, **kwargs))
            except TransicaoBloqueada as exc:
                resultado.recusados[obj.pk] = exc.erros
        return resultado

    def iniciar(self, obj, usuario=None, *, estado: str | None = None):
        """Coloca um objeto novo (ou sem estado) no estado inicial da versão vigente e registra.

        ``estado`` escolhe outro ponto de partida, desde que declarado com ``entrada: true``.
        """
        from .models import TransicaoRegistro

        if obj.estado:
            raise TransicaoBloqueada([f"Registro já iniciado no estado '{obj.estado}'."])
        inicial = self.definicao.estado_inicial
        if estado and estado != inicial.codigo:
            candidato = self.definicao.estados.get(estado)
            if candidato is None or not candidato.entrada:
                raise TransicaoBloqueada([f"'{estado}' não é estado de entrada do workflow {self.nome}."])
            inicial = candidato
        if getattr(usuario, "pk", None):
            obj._history_user = usuario
        with transaction.atomic():
            obj.estado = inicial.codigo
            obj.workflow_versao = self.definicao.versao
            obj._transicao_em_curso = True
            try:
                obj.save()
            finally:
                obj._transicao_em_curso = False
            TransicaoRegistro.objects.create(
                content_type=_content_type(obj), object_id=obj.pk, workflow=self.nome,
                workflow_versao=self.definicao.versao, transicao="__inicio__", estado_origem="",
                estado_destino=inicial.codigo, usuario=usuario if getattr(usuario, "pk", None) else None,
            )
        return obj


def _content_type(obj):
    from django.contrib.contenttypes.models import ContentType
    return ContentType.objects.get_for_model(obj)


def _permissoes_concedidas(usuario) -> set[str]:
    """Permissões dadas ao usuário diretamente ou por grupo (``app_label.codename``), sem o atalho de superusuário."""
    from django.contrib.auth.models import Permission
    from django.db.models import Q

    return {
        f"{app}.{codigo}" for app, codigo in Permission.objects.filter(
            Q(user=usuario) | Q(group__user=usuario)
        ).values_list("content_type__app_label", "codename").distinct()
    }
