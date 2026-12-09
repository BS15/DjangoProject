"""Infraestrutura da suíte de fluxos documentados (tests/).

Princípios:

* **Personas reais**: os usuários de teste recebem exatamente os grupos
  provisionados pelo comando ``setup_headstart`` (perfis canônicos descritos em
  ``docs/governanca/catalogo_permissoes_grupos.md``). Assim, uma divergência entre
  o catálogo de grupos e as permissões exigidas pelas views aparece no teste.
* **Etapas isoladas**: ``ProcessoBuilder.em_status`` coloca um processo
  diretamente em qualquer status da esteira, já com o lastro documental que os
  turnpikes exigem. Cada etapa do fluxo feliz é testada de forma independente,
  então um defeito numa etapa não esconde defeitos nas seguintes.
* **Sem efeitos colaterais**: MEDIA_ROOT vai para um diretório temporário.
"""

from __future__ import annotations

import io
import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from html.parser import HTMLParser

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import Client
from pypdf import PdfWriter

from apps.cadastros.models import Credor
from apps.pagamentos.domain_models import (
    ComprovanteDePagamento,
    DocumentoOrcamentario,
    DocumentoProcesso,
    EstadoProcesso,
    FormasDePagamento,
    Processo,
    ReuniaoConselho,
    TiposDeDocumento,
    TiposDePagamento,
)
from commons.workflow.carga import posicionar

# ---------------------------------------------------------------------------
# Ordem canônica da esteira (docs/fluxos/pagamentos.md §1)
# ---------------------------------------------------------------------------
ESTEIRA_FELIZ = [
    EstadoProcesso.A_EMPENHAR,
    EstadoProcesso.AGUARDANDO_LIQUIDACAO,
    EstadoProcesso.A_PAGAR_PENDENTE_AUTORIZACAO,
    EstadoProcesso.A_PAGAR_ENVIADO_PARA_AUTORIZACAO,
    EstadoProcesso.A_PAGAR_AUTORIZADO,
    EstadoProcesso.LANCADO_AGUARDANDO_COMPROVANTE,
    EstadoProcesso.PAGO_EM_CONFERENCIA,
    EstadoProcesso.PAGO_A_CONTABILIZAR,
    EstadoProcesso.CONTABILIZADO_CONSELHO,
    EstadoProcesso.APROVADO_PENDENTE_ARQUIVAMENTO,
    EstadoProcesso.ARQUIVADO,
]

# Grupos canônicos (setup_headstart) -> nome curto da persona
GRUPOS_CANONICOS = {
    "operador": "FUNCIONARIO(A) CONTAS A PAGAR",
    "supervisor": "SUPERVISOR(A) CONTAS A PAGAR",
    "ordenador": "ORDENADOR(A) DE DESPESA",
    "contador": "CONTADOR(A)",
    "conselheiro": "CONSELHEIRO(A) FISCAL",
    "operador_retencoes": "OPERADOR(A) DE RETENÇÕES",
}


def pdf_bytes(paginas: int = 1) -> bytes:
    writer = PdfWriter()
    for _ in range(paginas):
        writer.add_blank_page(width=200, height=200)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def pdf_upload(nome: str = "documento.pdf") -> SimpleUploadedFile:
    return SimpleUploadedFile(nome, pdf_bytes(), content_type="application/pdf")


def status_de(processo: Processo) -> str:
    """Estado atual do processo (código ``EstadoProcesso``) lido do banco (sempre fresco)."""
    processo.refresh_from_db()
    return processo.estado


def transicao_para(processo: Processo, destino: str) -> str:
    """Código da transição do fluxo feliz que leva ``processo`` (no estado atual) a ``destino``.

    Ignora as de cancelamento (levam a ``cancelado_anulado`` de qualquer etapa) e as cuja condição
    ``quando`` não vale para o processo.
    """
    from commons.workflow.api import get_workflow

    wf = get_workflow(processo)
    candidatas = [
        t.codigo for t in wf.definicao.transicoes_de(processo.estado)
        if t.destino == destino and not t.codigo.startswith("cancelar") and wf._condicoes_ok(processo, t.quando)
    ]
    assert len(candidatas) == 1, f"{processo.estado} -> {destino}: transições {candidatas}"
    return candidatas[0]


def avancar(processo: Processo, destino: str, usuario, **kwargs):
    """Executa pelo motor a transição que leva ``processo`` a ``destino``."""
    return processo.transicionar(transicao_para(processo, destino), usuario, **kwargs)


def mensagens(response) -> list[str]:
    """Mensagens do framework ``messages`` presentes na resposta (seguindo redirect)."""
    return [str(m) for m in response.context["messages"]] if response.context else []


class _ColetorDeFormularios(HTMLParser):
    """Coleta os <form> de uma página: ``action``, campos ocultos e botões de envio nomeados."""

    def __init__(self):
        super().__init__()
        self.formularios: list[dict] = []
        self._atual: dict | None = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "form":
            self._atual = {"action": attrs.get("action") or "", "ocultos": {}, "botoes": []}
            self.formularios.append(self._atual)
        elif self._atual is not None and tag == "input" and attrs.get("type") == "hidden" and attrs.get("name"):
            if attrs["name"] != "csrfmiddlewaretoken":
                self._atual["ocultos"][attrs["name"]] = attrs.get("value", "")
        elif self._atual is not None and tag == "button" and attrs.get("name"):
            self._atual["botoes"].append((attrs["name"], attrs.get("value", "")))

    def handle_endtag(self, tag):
        if tag == "form":
            self._atual = None


def submeter_formulario(persona, pagina: str, action: str, dados: dict | None = None, botao: str | None = None):
    """Abre ``pagina``, acha o formulário que posta em ``action`` e o envia como o navegador faria.

    Garante que a ação é alcançável pela interface (BUG-056): falha se a página não tiver o formulário.
    Envia os campos ocultos do formulário, o botão ``botao`` (valor do botão nomeado) e ``dados``.
    """
    resposta = persona.get(pagina)
    assert resposta.status_code == 200, f"GET {pagina} retornou {resposta.status_code}"
    coletor = _ColetorDeFormularios()
    coletor.feed(resposta.content.decode())
    formularios = [f for f in coletor.formularios if (f["action"] or pagina) == action]
    assert formularios, f"{pagina} não tem formulário que poste em {action}"
    formulario = formularios[0]
    corpo = dict(formulario["ocultos"])
    if botao is not None:
        nome = next((n for n, v in formulario["botoes"] if v == botao), None)
        assert nome, f"Formulário de {action} em {pagina} não tem botão de valor {botao!r}"
        corpo[nome] = botao
    corpo.update(dados or {})
    return persona.post(action, corpo)


# ---------------------------------------------------------------------------
# Ambiente
# ---------------------------------------------------------------------------
@pytest.fixture(autouse=True)
def _ambiente_isolado(settings, tmp_path):
    settings.MEDIA_ROOT = str(tmp_path / "media")
    # Em CI DEBUG=False liga SECURE_SSL_REDIRECT; o client de teste usa http.
    settings.SECURE_SSL_REDIRECT = False


@pytest.fixture
def headstart(db):
    """Executa o bootstrap oficial (catálogos + grupos) exatamente como em produção."""
    call_command("setup_headstart", stdout=io.StringIO())


# ---------------------------------------------------------------------------
# Personas
# ---------------------------------------------------------------------------
@dataclass
class Persona:
    user: object
    client: Client

    def get(self, *args, **kwargs):
        return self.client.get(*args, **kwargs)

    def post(self, *args, **kwargs):
        return self.client.post(*args, **kwargs)


def _criar_usuario(prefixo: str, *, grupos=(), perms=(), superuser=False):
    User = get_user_model()
    username = f"{prefixo}_{uuid.uuid4().hex[:6]}"
    if superuser:
        user = User.objects.create_superuser(username=username, password="x", email=f"{username}@ex.com")
    else:
        user = User.objects.create_user(username=username, password="x", email=f"{username}@ex.com")
    for nome in grupos:
        user.groups.add(Group.objects.get(name=nome))
    for perm in perms:
        app_label, codename = perm.split(".")
        user.user_permissions.add(Permission.objects.get(content_type__app_label=app_label, codename=codename))
    # Não propaga exceções: o teste observa o HTTP 500 como o usuário veria.
    client = Client(raise_request_exception=False)
    client.force_login(user)
    return Persona(user=user, client=client)


@pytest.fixture
def persona_factory(headstart):
    """Cria usuários logados: ``persona_factory("x", grupos=[...], perms=[...])``."""
    return _criar_usuario


@pytest.fixture
def personas(headstart):
    """Uma persona por grupo canônico + superusuário + usuário sem permissões."""
    p = {curto: _criar_usuario(curto, grupos=[grupo]) for curto, grupo in GRUPOS_CANONICOS.items()}
    p["admin"] = _criar_usuario("admin", superuser=True)
    p["sem_permissao"] = _criar_usuario("semperm")
    return p


@pytest.fixture
def anonimo():
    return Client()


# ---------------------------------------------------------------------------
# Construtor de processos em qualquer etapa da esteira
# ---------------------------------------------------------------------------
class ProcessoBuilder:
    def __init__(self):
        self._seq = 0

    # -- catálogos ---------------------------------------------------------
    @staticmethod
    def tipo_pagamento(nome: str = "CONTAS FIXAS"):
        obj, _ = TiposDePagamento.objects.get_or_create(tipo_pagamento=nome)
        return obj

    @staticmethod
    def forma_pagamento(nome: str = "PIX"):
        obj, _ = FormasDePagamento.objects.get_or_create(forma_pagamento=nome)
        return obj

    @staticmethod
    def tipo_documento(nome: str, tipo_pagamento=None):
        obj = TiposDeDocumento.objects.filter(tipo_documento__iexact=nome).first()
        return obj or TiposDeDocumento.objects.create(tipo_documento=nome, tipo_pagamento=tipo_pagamento)

    def credor(self, **extra):
        self._seq += 1
        dados = {
            "nome": f"Credor Teste {uuid.uuid4().hex[:6]}",
            "cpf_cnpj": f"{uuid.uuid4().int % 10**11:011d}",
            "tipo": "PF",
        }
        dados.update(extra)
        return Credor.objects.create(**dados)

    # -- lastro documental -------------------------------------------------
    def anexar(self, processo, tipo_nome: str, *, ordem=None, conteudo=None):
        documento = DocumentoProcesso.objects.create(
            processo=processo,
            tipo=self.tipo_documento(tipo_nome, processo.tipo_pagamento),
            ordem=ordem or processo.documentos.count() + 1,
            arquivo=ContentFile(pdf_bytes(), name=f"{uuid.uuid4().hex[:6]}.pdf"),
        )
        if conteudo is not None:
            # Arquivo vazio/corrompido no storage (o upload recusa; os turnpikes precisam recusar também).
            with documento.arquivo.storage.open(documento.arquivo.name, "wb") as destino:
                destino.write(conteudo)
        return documento

    def documento_orcamentario(self, processo, numero="2026NE000123"):
        self.anexar(processo, "DOCUMENTOS ORÇAMENTÁRIOS")
        return DocumentoOrcamentario.objects.create(
            processo=processo,
            tipo=self.tipo_documento("DOCUMENTOS ORÇAMENTÁRIOS", processo.tipo_pagamento),
            arquivo=ContentFile(pdf_bytes(), name="empenho.pdf"),
            numero_nota_empenho=numero,
            data_empenho=date(2026, 1, 10),
            ano_exercicio=2026,
        )

    def nota_fiscal(self, processo, *, atestada=True, valor=None, fiscal=None):
        from apps.retencoes.models import DocumentoFiscal, LiquidacaoDocumentoFiscal

        valor = valor if valor is not None else processo.valor_bruto
        nota = DocumentoFiscal.objects.create(
            processo=processo,
            cnpj_emitente="11222333000181",
            numero_nota_fiscal=f"NF-{uuid.uuid4().hex[:5]}",
            data_emissao=date(2026, 1, 5),
            valor_bruto=valor,
            valor_liquido=valor,
            atestada=atestada,
        )
        # DocumentoFiscal.save() já cria a liquidação; apenas atribuímos o fiscal.
        liquidacao, _ = LiquidacaoDocumentoFiscal.objects.get_or_create(documento_fiscal=nota)
        if fiscal is not None:
            liquidacao.fiscal_contrato = fiscal
            liquidacao.save(update_fields=["fiscal_contrato"])
        return nota

    def comprovante(self, processo, valor=None):
        valor = valor if valor is not None else processo.valor_liquido
        self.anexar(processo, "COMPROVANTE DE PAGAMENTO", ordem=99)
        return ComprovanteDePagamento.objects.create(
            processo=processo,
            valor_pago=valor,
            data_pagamento=date(2026, 2, 1),
            credor_nome=processo.credor.nome,
            arquivo=ContentFile(pdf_bytes(), name="comprovante.pdf"),
            tipo=self.tipo_documento("COMPROVANTE DE PAGAMENTO"),
        )

    # -- construção ----------------------------------------------------------
    def criar(self, status=EstadoProcesso.A_EMPENHAR, *, tipo="CONTAS FIXAS", forma="PIX",
              valor=Decimal("1000.00"), **extra):
        """Processo já no estado ``status`` (código), gravado por carga direta, sem transição."""
        processo = Processo(
            credor=extra.pop("credor", None) or self.credor(),
            valor_bruto=valor,
            valor_liquido=valor,
            forma_pagamento=self.forma_pagamento(forma),
            tipo_pagamento=self.tipo_pagamento(tipo),
            data_vencimento=date(2099, 12, 31),  # futuro: pagamento após o vencimento é vedado
            data_pagamento=date(2026, 2, 1),
            **extra,
        )
        return posicionar(processo, status)

    def em_status(self, status, *, com_lastro=True, reuniao=None, **kwargs):
        """Processo em ``status`` com o lastro que as etapas anteriores teriam produzido."""
        processo = self.criar(status, **kwargs)
        if not com_lastro:
            return processo
        idx = ESTEIRA_FELIZ.index(status) if status in ESTEIRA_FELIZ else len(ESTEIRA_FELIZ)
        # Lastro necessário para o turnpike de saída da etapa atual também é incluído,
        # para que a "próxima transição" do fluxo feliz seja possível.
        self.documento_orcamentario(processo)
        if idx >= ESTEIRA_FELIZ.index(EstadoProcesso.AGUARDANDO_LIQUIDACAO):
            self.nota_fiscal(processo)
        if idx >= ESTEIRA_FELIZ.index(EstadoProcesso.LANCADO_AGUARDANDO_COMPROVANTE):
            self.comprovante(processo)
        if idx >= ESTEIRA_FELIZ.index(EstadoProcesso.CONTABILIZADO_CONSELHO):
            processo.reuniao_conselho = reuniao or self.reuniao()
            processo.save(update_fields=["reuniao_conselho"])
        return processo

    @staticmethod
    def reuniao(numero=None, status=None):
        dados = {"numero": numero or 16, "trimestre_referencia": "1º Trimestre / 2026"}
        if status:
            dados["status"] = status
        return ReuniaoConselho.objects.create(**dados)


@pytest.fixture
def builder(headstart):
    return ProcessoBuilder()


def baixa_do_recolhimento(recolhimento, usuario, *, guia: bool = True, comprovante: bool = True):
    """Semeia o caminho até a confirmação: guia anexada, processo lançado e baixa com o comprovante do banco.

    A baixa (etapa de comprovantes do contas a pagar) é semeada direto: o comprovante vira documento do
    processo e o efeito ``comprovante_para_o_recolhimento`` o liga ao recolhimento.
    """
    from apps.pagamentos.domain_models import (
        DocumentoProcesso,
        Processo,
        TiposDeDocumento,
    )
    from apps.retencoes.services.impostos import (
        anexar_guia_recolhimento,
        vincular_comprovante_do_processo,
    )

    if guia and not recolhimento.guia_id:
        anexar_guia_recolhimento(
            recolhimento.pk, SimpleUploadedFile("darf.pdf", pdf_bytes(), content_type="application/pdf"),
            recolhimento.total_retido, date(2099, 12, 31), usuario,
        )
    processo = Processo.objects.get(pk=recolhimento.processo_recolhimento_id)
    if processo.estado != "lancado_aguardando_comprovante":
        posicionar(processo, "lancado_aguardando_comprovante")
    if comprovante:
        tipo = TiposDeDocumento.objects.filter(tipo_documento__iexact="Comprovante de Pagamento").first() \
            or TiposDeDocumento.objects.create(tipo_documento="Comprovante de Pagamento")
        DocumentoProcesso.objects.create(
            processo=processo, tipo=tipo, ordem=99,
            arquivo=ContentFile(pdf_bytes(), name=f"Comprovante_Proc_{processo.pk}_1.pdf"),
        )
        vincular_comprovante_do_processo(processo)
    recolhimento.refresh_from_db()
    return recolhimento
