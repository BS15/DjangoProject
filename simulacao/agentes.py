"""Agentes Claude (Fase 1): as ferramentas do Balcão e os três papéis que decidem com IA.

- Ordenador: autoriza ou recusa pagamentos e autoriza as diárias em que é proponente.
- Beneficiário (quem pede a diária, inclusive a secretaria por outra pessoa): pede a diária, anexa
  o que o sistema exigir e presta contas depois da viagem.
- Analista da prestação (contas a pagar): aceita a prestação de contas da diária ou devolve para correção.

As ferramentas só enxergam e fazem o que a tela daquela pessoa mostra: leitura pelo motor de
workflow, escrita pelas views reais (``Balcao``). A persona de cada papel fica no acervo
(``acervo/personas/<papel>.md``), não no código: as regras do órgão são configuração.
"""

from __future__ import annotations

import datetime as dt
import functools
import hashlib
import io
import json
import unicodedata

from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ObjectDoesNotExist

from apps.pagamentos.domain_models import Processo
from apps.pagamentos.models import TiposDocumento
from apps.verbas_indenizatorias.constants import EstadoVerba
from apps.verbas_indenizatorias.forms import DiariaForm, usuarios_proponentes
from apps.verbas_indenizatorias.models import (
    Diaria,
    MeiosDeTransporte,
    PrestacaoContasDiaria,
    ReembolsoCombustivel,
)
from commons.workflow.models import TransicaoRegistro

from .achados import CATEGORIAS_DE_ACHADO, GRAVIDADES, lista_para_o_agente
from .balcao import Resultado, ref_processo
from .balcao_verbas import objeto_da_ref, ref_de
from .carga import Caso, contatos_atendidos, responder_contato
from .documentos import pdf_do_documento

# Conversas seguidas sem decisão sobre o mesmo item antes de o agente parar de ser chamado para ele,
# e teto de conversas por item na rodada (evita vaivém sem fim entre dois agentes, que só gasta).
MAX_CONVERSAS_SEM_DECISAO = 2
MAX_CONVERSAS_POR_ITEM = 4


def _sem_acento(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", str(texto or "")) if unicodedata.category(c) != "Mn").lower()


def _texto_pdf(conteudo: bytes) -> str:
    from pypdf import PdfReader

    try:
        leitor = PdfReader(io.BytesIO(conteudo))
        return "\n".join((pagina.extract_text() or "") for pagina in leitor.pages).strip() or "(PDF sem texto)"
    except Exception as exc:  # noqa: BLE001 - PDF ruim é informação para o agente
        return f"(não foi possível ler o PDF: {exc})"


def _rs(valor) -> str:
    return f"R$ {valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".") if valor is not None else "—"


def _historico(obj) -> list[str]:
    registros = TransicaoRegistro.objects.filter(
        content_type=ContentType.objects.get_for_model(obj), object_id=obj.pk).order_by("criado_em", "pk")
    linhas = []
    for r in registros:
        quem = r.usuario.get_full_name() or r.usuario.username if r.usuario else "sistema"
        linha = f"- {r.criado_em:%d/%m/%Y} {r.transicao} ({r.estado_origem or '—'} → {r.estado_destino}) por {quem}"
        if r.justificativa:
            linha += f': "{r.justificativa}"'
        linhas.append(linha)
    return linhas or ["- (sem tramitação registrada)"]


def _documentos(qs) -> list[str]:
    return [f"- documento {d.pk}: {d.tipo.tipo_documento if d.tipo_id else '(sem tipo)'} — {d.arquivo.name.rsplit('/', 1)[-1]}"
            for d in qs.order_by("ordem", "pk")] or ["- (nenhum documento)"]


def texto_processo(p: Processo) -> str:
    credor = p.credor
    linhas = [
        f"processo:{p.pk} — {p.rotulo_estado}",
        f"Credor: {credor.nome if credor else '—'} (CPF/CNPJ {credor.cpf_cnpj if credor else '—'})",
        f"Tipo: {p.tipo_pagamento or '—'}; forma de pagamento: {p.forma_pagamento or '—'}; "
        f"vencimento: {p.data_vencimento:%d/%m/%Y}" if p.data_vencimento else
        f"Tipo: {p.tipo_pagamento or '—'}; forma de pagamento: {p.forma_pagamento or '—'}; vencimento: —",
        f"Valor bruto {_rs(p.valor_bruto)}; valor líquido {_rs(p.valor_liquido)}",
    ]
    if p.conta_id:
        linhas.append(f"Conta bancária do processo: {p.conta}")
    if p.detalhamento or p.observacao:
        linhas.append(f"Detalhamento: {p.detalhamento or ''} {p.observacao or ''}".strip())
    notas = list(p.notas_fiscais.all())
    linhas.append("Notas fiscais:" if notas else "Notas fiscais: nenhuma")
    for n in notas:
        linhas.append(f"- NF {n.numero_nota_fiscal}/{n.serie_nota_fiscal or '-'} de {n.nome_emitente or '—'} "
                      f"(CNPJ {n.cnpj_emitente}), emissão {n.data_emissao:%d/%m/%Y}, bruto {_rs(n.valor_bruto)}, "
                      f"líquido {_rs(n.valor_liquido)}, {'atestada' if n.atestada else 'NÃO atestada'}, "
                      f"{_fiscal_da_nota(n)}")
    for d in p.diarias.all():
        linhas.append(f"- paga a diaria:{d.pk} de {d.beneficiario} ({_rs(d.valor_total)})")
    for r in p.reembolsos_combustivel.all():
        linhas.append(f"- paga o reembolso:{r.pk} (combustível da diaria:{r.diaria_id}) de {r.beneficiario} "
                      f"({_rs(r.valor_total)})")
    for j in p.jetons.all():
        linhas.append(f"- paga o jeton #{j.pk} de {j.beneficiario} ({_rs(j.valor_total)})")
    for a in p.auxilios_representacao.all():
        linhas.append(f"- paga o auxílio de representação #{a.pk} de {a.beneficiario} ({_rs(a.valor_total)})")
    devolucoes = list(p.devolucoes.all())
    if devolucoes:  # a tela do processo mostra as devoluções (ex.: saldo e glosas do suprimento recolhidos)
        linhas.append("Devoluções registradas:")
        linhas += [f"- {_rs(d.valor_devolvido)} em {d.data_devolucao:%d/%m/%Y}"
                   f"{' (com comprovante)' if d.comprovante else ''}: {d.motivo}" for d in devolucoes]
    linhas += ["Documentos:", *_documentos(p.documentos.all()), "Tramitação:", *_historico(p)]
    return "\n".join(linhas)


def _fiscal_da_nota(nota) -> str:
    fiscal = getattr(getattr(nota, "liquidacao", None), "fiscal_contrato", None)
    if fiscal is None:
        return "sem fiscal designado (o contas a pagar atesta)"
    return f"fiscal designado: {fiscal.get_full_name() or fiscal.username}"


def texto_reembolso(r) -> str:
    linhas = [
        f"reembolso:{r.pk} — {r.rotulo_estado} (combustível da diaria:{r.diaria_id})",
        (f"Beneficiário: {r.beneficiario}; de {r.cidade_origem} para {r.cidade_destino}; "
         f"saída {r.data_saida:%d/%m/%Y}, retorno {r.data_retorno:%d/%m/%Y}"),
        (f"Distância total: {r.distancia_km or '—'} km; preço médio do combustível: {r.preco_combustivel or '—'}; "
         f"percentual: {r.percentual_reembolso or '—'}%; valor {_rs(r.valor_total)}"),
        f"Processo de pagamento: {'processo:' + str(r.processo_id) if r.processo_id else 'ainda não agrupado'}",
        "Trechos:", *[f"- {t}" for t in r.trechos.all()],
        "Documentos:", *_documentos(r.documentos.all()), "Tramitação:", *_historico(r),
    ]
    return "\n".join(linhas)


def texto_suprimento(s) -> str:
    """Suprimento de fundos e a sua prestação (antes detalhar dava erro de tipo: tratava como diária)."""
    linhas = [
        f"suprimento:{s.pk} — {s.rotulo_estado}",
        f"Suprido: {s.suprido}; lotação: {s.lotacao}; valor {_rs(s.valor_liquido)}",
        f"Período de aplicação: {s.inicio_periodo:%d/%m/%Y} a {s.fim_periodo:%d/%m/%Y}",
        f"Processo de pagamento: {'processo:' + str(s.processo_id) if s.processo_id else '—'}",
        "Despesas:",
    ]
    for d in s.despesas.order_by("data", "pk"):
        linhas.append(f"- {d.data:%d/%m/%Y} {d.estabelecimento} (CNPJ/CPF {d.cnpj_cpf or '—'}), NF/cupom "
                      f"{d.nota_fiscal}: {d.detalhamento} — {_rs(d.valor)}")
        linhas += [f"    ⚠ {a}" for a in d.alertas_revisao]  # os avisos que a tela de revisão mostra
        if d.glosada:
            linhas.append(f"    GLOSADA: {d.motivo_glosa}")
    if not s.despesas.exists():
        linhas.append("- nenhuma")
    linhas.append(f"Despesas aceitas: {_rs(s.valor_gasto)}; glosado: {_rs(s.valor_glosado)}; "
                  f"saldo a recolher: {_rs(s.saldo_remanescente)}")
    prestacao = getattr(s, "prestacao_contas", None)  # reverso OneToOne: ausente levanta AttributeError
    if prestacao is not None:
        linhas.append(f"Prestação de contas prestacao_suprimento:{prestacao.pk}: {prestacao.rotulo_estado}")
        linhas.append(f"Devolução comprovada: {_rs(prestacao.total_devolvido)}; falta comprovar: "
                      f"{_rs(prestacao.valor_a_comprovar)}")
        linhas += [f"Acréscimo do reenvio: {a.get_tipo_display()}" + (f" {_rs(a.valor)}" if a.valor else "")
                   for a in prestacao.anexos_correcao.all()]
        if prestacao.motivo_devolucao:
            linhas.append(f"Última devolução para correção: {prestacao.motivo_devolucao}")
    linhas += ["Tramitação:", *_historico(s)]
    return "\n".join(linhas)


def texto_diaria(d: Diaria) -> str:
    prestacao = PrestacaoContasDiaria.objects.filter(diaria=d).first()
    linhas = [
        f"diaria:{d.pk} — {d.rotulo_estado}",
        f"Beneficiário: {d.beneficiario} (cargo/função: {getattr(d.beneficiario, 'cargo_funcao', '') or '—'})",
        f"Proponente: {d.proponente.get_full_name() or d.proponente.username if d.proponente else '—'}",
        f"De {d.cidade_origem} para {d.cidade_destino}; saída {d.data_saida:%d/%m/%Y}, retorno {d.data_retorno:%d/%m/%Y}",
        f"Meio de transporte: {d.meio_de_transporte or '—'}; fora da jurisdição: {'sim' if d.fora_da_jurisdicao else 'não'}",
        f"Objetivo: {d.objetivo}",
        f"Quantidade: {d.quantidade_diarias}; valor total {_rs(d.valor_total)}",
        "Documentos do pedido:", *_documentos(d.documentos.all()),
    ]
    for r in d.reembolsos_combustivel.all():
        # Como o card "Reembolso de combustível" da tela da diária (que o proponente também vê).
        valor = _rs(r.valor_total) if r.distancia_km is not None else "km e valor a informar pelo contas a pagar"
        linhas.append(f"Reembolso de combustível reembolso:{r.pk}: {r.rotulo_estado}; {valor}")
        linhas += [f"  - trecho {t}" for t in r.trechos.all()]
    if prestacao is not None:
        linhas += [f"Prestação de contas prestacao:{prestacao.pk}: {prestacao.rotulo_estado}",
                   "Comprovantes da prestação:", *_documentos(prestacao.documentos.all()),
                   "Tramitação da prestação:", *_historico(prestacao)]
    linhas += ["Tramitação da diária:", *_historico(d)]
    return "\n".join(linhas)


def _documento_do_objeto(obj, documento_id: int):
    if isinstance(obj, Processo):
        return obj.documentos.filter(pk=documento_id).first()
    if isinstance(obj, Diaria):
        prestacao = PrestacaoContasDiaria.objects.filter(diaria=obj).first()
        return (obj.documentos.filter(pk=documento_id).first()
                or (prestacao.documentos.filter(pk=documento_id).first() if prestacao else None))
    if isinstance(obj, PrestacaoContasDiaria):
        return obj.documentos.filter(pk=documento_id).first() or obj.diaria.documentos.filter(pk=documento_id).first()
    if isinstance(obj, ReembolsoCombustivel):
        return obj.documentos.filter(pk=documento_id).first()
    return None


def tipos_documento_verbas() -> list[str]:
    return list(TiposDocumento.objects.filter(
        ativo=True, tipo_pagamento__tipo_pagamento__iexact="VERBAS INDENIZATÓRIAS",
    ).order_by("tipo_documento").values_list("tipo_documento", flat=True))


RESUMO_ANTERIOR_MAX = 1500  # caracteres do resumo do último expediente que voltam no pedido do dia


def memoria_de_leitura(politica, chave: str, texto: str, dia, completo: bool = False) -> str:
    """Releitura de documento que não mudou: devolve só o início e a data da primeira leitura.

    O agente não lembra de um expediente para o outro e relia os mesmos PDFs (25% a 45% das leituras nas
    rodadas de 08/12). O resumo do último expediente (ver ``executar``) leva o que ele concluiu; aqui, a
    releitura custa poucas linhas, e ``completo=True`` devolve o texto inteiro."""
    lidos = politica.__dict__.setdefault("lidos", {})
    assinatura = hashlib.sha256(texto.encode("utf-8")).hexdigest()
    anterior = lidos.get(chave)
    if anterior and anterior[1] == assinatura and not completo:
        quando = anterior[0]
        return (f"(Você já leu este documento em {quando:%d/%m/%Y} e ele não mudou. Início do texto abaixo; "
                "peça completo=true para o texto inteiro.)\n" + texto[:800])
    lidos[chave] = (dia, assinatura)
    return texto


class Kit:
    """Ferramentas de um agente num dia. Toda chamada vai para a conversa; toda ação vira um Resultado."""

    papel = ""

    def __init__(self, politica):
        from anthropic import beta_tool

        self._beta_tool = beta_tool
        self.pol = politica
        self.balcao = politica.balcao
        self.ctx = politica.ctx
        self.conversa = None
        self.resultados: list[Resultado] = []
        self.decididos: set[str] = set()
        funcoes = self.funcoes()
        if self.registrar_pergunta_de_regra not in funcoes:  # todo agente pode perguntar e seguir em frente
            funcoes = [*funcoes, self.registrar_pergunta_de_regra]
        if self.registrar_achado not in funcoes:  # e registrar o motivo concreto de uma recusa ou retenção
            funcoes = [*funcoes, self.registrar_achado]
        self.ferramentas = [self._embrulhar(f) for f in funcoes]

    cabecalho = ""

    def funcoes(self) -> list:
        return [self.detalhar, self.ler_documento, self.registrar_observacao]

    def pendencias(self) -> list[tuple[str, str]]:
        """[(chave "ref@estado", linha do pedido do dia)]: o que justifica chamar o agente hoje."""
        return []

    def depois_da_conversa(self, chaves: list[str]) -> None:
        pass

    def novidades_fora_do_sistema(self) -> str:
        """O que o agente vê fora das telas do GeCap (caixa postal, respostas, arquivos em mãos). Entra no
        retrato que decide se vale chamar o agente de novo (ver ``executar``)."""
        partes = list(getattr(self.pol, "mensagens_recebidas", []))
        partes += sorted(getattr(self.pol, "recebidos", {}))
        return "\n".join(partes)

    def _embrulhar(self, metodo):
        @functools.wraps(metodo)
        def chamada(*args, **kwargs):
            try:
                saida = metodo(*args, **kwargs)
            except Exception as exc:  # noqa: BLE001 - o erro volta para o agente e fica no trace
                saida = f"ERRO: {type(exc).__name__}: {exc}"
            if self.conversa is not None:
                self.conversa.chamadas.append({"ferramenta": metodo.__name__, "entrada": kwargs or list(args),
                                               "saida": saida[:2000]})
            progresso = getattr(self.ctx.ia, "progresso", None)
            if progresso is not None:
                progresso.ferramenta(metodo.__name__, kwargs or list(args), saida)
            return saida

        return self._beta_tool(chamada)

    # ---------------------------------------------------------------- apoio
    def _caso(self, ref: str) -> str:
        if ref.startswith(("pedido:", "expediente:")):
            return ref.split(":", 1)[1]
        if ref.startswith("processo:"):
            return self.ctx.caso_do_processo.get(int(ref.split(":")[1]), "")
        obj = objeto_da_ref(ref)
        if isinstance(obj, PrestacaoContasDiaria):
            ref = ref_de(obj.diaria)
        return self.ctx.caso_da_ref.get(ref, "")

    def _acao(self, resultado: Resultado, ref: str = "", *, decide: bool = True) -> str:
        resultado.dados.setdefault("caso", self._caso(resultado.ref or ref) if (resultado.ref or ref) else "")
        resultado.dados["agente_ia"] = True
        self.resultados.append(resultado)
        if resultado.ok and decide:
            self.decididos.update(r for r in (resultado.ref, ref) if r)
        return resultado.como_texto()

    def refs_visiveis(self) -> set[str]:
        return set()

    def _objeto(self, ref: str):
        ref = ref.strip()
        visiveis = self.refs_visiveis()
        if ref in visiveis:
            return objeto_da_ref(ref)
        # A verba paga por um processo da sua caixa também pode ser consultada (a tela do processo a lista).
        try:
            obj = objeto_da_ref(ref)
        except (KeyError, ValueError, ObjectDoesNotExist):
            obj = None
        processo_id = getattr(obj, "processo_id", None)
        if processo_id and f"processo:{processo_id}" in visiveis:
            return obj
        # A prestação e o reembolso ligados a uma diária visível aparecem na própria tela da diária
        # (o beneficiário abre a sua prestação; o proponente vê o card do reembolso).
        diaria_id = getattr(obj, "diaria_id", None)
        if diaria_id and f"diaria:{diaria_id}" in visiveis:
            return obj
        raise PermissionError(f"{ref} não aparece para você (itens visíveis: {', '.join(sorted(visiveis)) or 'nenhum'})")

    # ----------------------------------------------------------- ferramentas
    def detalhar(self, ref: str) -> str:
        """Mostra os dados de um item: valores, documentos anexados (com o número de cada um) e a tramitação.

        Args:
            ref: Referência do item, como aparece na sua caixa (ex.: processo:12, diaria:3, prestacao:2).
        """
        obj = self._objeto(ref)
        if isinstance(obj, Processo):
            return texto_processo(obj)
        if isinstance(obj, PrestacaoContasDiaria):
            return texto_diaria(obj.diaria)
        if isinstance(obj, ReembolsoCombustivel):
            return texto_reembolso(obj)
        if isinstance(obj, Diaria):
            return texto_diaria(obj)
        from apps.suprimentos.models import (
            PrestacaoContasSuprimento,
            SuprimentoDeFundos,
        )

        if isinstance(obj, PrestacaoContasSuprimento):
            obj = obj.suprimento
        if isinstance(obj, SuprimentoDeFundos):
            return texto_suprimento(obj)
        return f"{ref}: tipo de item sem detalhe nesta ferramenta; consulte o processo de pagamento dele."

    def ler_documento(self, ref: str, documento: int, completo: bool = False) -> str:
        """Lê o texto de um documento anexado a um item. Documento que você já leu e não mudou volta só com o
        início e a data da leitura anterior; peça completo=true para o texto inteiro.

        Args:
            ref: Referência do item (ex.: processo:12).
            documento: Número do documento, como aparece em detalhar.
            completo: true para receber o texto inteiro mesmo que você já o tenha lido.
        """
        doc = _documento_do_objeto(self._objeto(ref), int(documento))
        if doc is None:
            return f"O documento {documento} não está anexado a {ref}."
        with doc.arquivo.open("rb") as f:
            texto = _texto_pdf(f.read())[:6000]
        return memoria_de_leitura(self.pol, f"{ref.strip()}#{documento}", texto, self.ctx.dia, completo)

    def registrar_observacao(self, texto: str, ref: str = "", gravidade: str = "media") -> str:
        """Anota algo estranho ou confuso no sistema (mensagem que não explica, tela que falta, regra duvidosa).

        Args:
            texto: O que você percebeu, em uma ou duas frases.
            ref: Item relacionado, se houver.
            gravidade: baixa, media ou alta.
        """
        try:  # o agente às vezes cita mais de um item no ref ("recolhimento:1, recolhimento:2")
            caso = self._caso(ref.split(",")[0].strip()) if ref else ""
        except (ValueError, LookupError, AttributeError):
            caso = ""
        self.ctx.achado("observacao_agente", f"[{gravidade}] {texto}", caso, ref, self.balcao.chave)
        return "Observação registrada."

    def registrar_achado(self, ref: str, categoria: str, evidencia: str, gravidade: str = "media") -> str:
        """Registra o problema concreto que você encontrou num item.

        Use sempre que recusar, devolver, segurar ou pedir correção por causa dele (antes ou depois da ação).
        Observação sobre a tela vai em registrar_observacao; dúvida de regra, em registrar_pergunta_de_regra.

        Args:
            ref: Item com o problema (ex.: processo:12, expediente:C05, diaria:3).
            categoria: Uma destas: {CATEGORIAS}.
            evidencia: O que mostra o problema, citando documento, valor ou data (uma ou duas frases).
            gravidade: baixa, media ou alta.
        """
        categoria = (categoria or "").strip().lower()
        if categoria not in CATEGORIAS_DE_ACHADO:
            return "Categoria desconhecida. Use uma destas:\n" + lista_para_o_agente()
        ref = (ref or "").strip()
        try:
            caso = self._caso(ref.split(",")[0].strip()) if ref else ""
        except (ValueError, LookupError, AttributeError):
            caso = ""
        gravidade = gravidade if gravidade in GRAVIDADES else "media"
        self.ctx.achado("achado", f"[{gravidade}] {categoria}: {evidencia}", caso, ref, self.balcao.chave,
                        categoria=categoria, gravidade=gravidade, evidencia=evidencia, papel_ia=self.papel)
        return "Achado registrado."

    def registrar_pergunta_de_regra(self, pergunta: str, padrao_adotado: str, ref: str = "") -> str:
        """Regra que o manual do setor e a tela não definem: registre a pergunta para a gestão e siga com o
        padrão adotado. Não pare nem recuse só por falta de regra.

        Args:
            pergunta: A regra que faltou, em uma frase (ex.: "Esta despesa de 2026 empenhada em 2027 exige
                reconhecimento de dívida?").
            padrao_adotado: O que você fez enquanto a regra não vem (ex.: "segui com o pagamento e anotei").
            ref: Item relacionado, se houver.
        """
        try:
            caso = self._caso(ref.split(",")[0].strip()) if ref else ""
        except (ValueError, LookupError, AttributeError):
            caso = ""
        self.ctx.achado("pergunta_de_regra", f"{pergunta} → padrão adotado: {padrao_adotado}", caso, ref,
                        self.balcao.chave)
        return "Pergunta registrada para a gestão. Siga com o padrão adotado."


Kit.registrar_achado.__doc__ = Kit.registrar_achado.__doc__.replace("{CATEGORIAS}", "; ".join(
    f"{c} ({d})" for c, d in CATEGORIAS_DE_ACHADO.items()))


# ============================================================== proponente e ordenador
class KitProponente(Kit):
    """Quem autoriza diárias (o proponente indicado no pedido)."""

    papel = "proponente"
    cabecalho = "Há diária(s) aguardando sua autorização como proponente:"

    def funcoes(self):
        return [self.ver_caixa_de_entrada, *super().funcoes(), self.autorizar_diaria]

    def processos_pendentes(self) -> list[Processo]:
        return []

    def diarias_pendentes(self) -> list[Diaria]:
        return [d for d in Diaria.objects.filter(proponente=self.balcao.usuario, estado=EstadoVerba.SOLICITADA)
                if "autorizar" in self.balcao.acoes_disponiveis(d)]

    def refs_visiveis(self):
        return {ref_processo(p) for p in self.processos_pendentes()} | {ref_de(d) for d in self.diarias_pendentes()}

    def pendencias(self):
        return ([(f"{ref_processo(p)}@{p.estado}", f"{ref_processo(p)}: pagamento a {p.credor}")
                 for p in self.processos_pendentes()]
                + [(f"{ref_de(d)}@{d.estado}", f"{ref_de(d)}: diária de {d.beneficiario}")
                   for d in self.diarias_pendentes()])

    def ver_caixa_de_entrada(self) -> str:
        """Lista o que aguarda sua decisão: pagamentos a autorizar (se for ordenador) e diárias em que você é o
        proponente."""
        linhas = [f"- processo:{p.pk}: {p.credor} — {_rs(p.valor_liquido)} — vence "
                  f"{p.data_vencimento:%d/%m/%Y}" if p.data_vencimento else f"- processo:{p.pk}: {p.credor}"
                  for p in self.processos_pendentes()]
        linhas += [f"- diaria:{d.pk}: {d.beneficiario} — {d.cidade_destino}, {d.data_saida:%d/%m} a "
                   f"{d.data_retorno:%d/%m} — {_rs(d.valor_total)}" for d in self.diarias_pendentes()]
        return "\n".join(linhas) or "Nada aguardando você hoje."

    def autorizar_diaria(self, ref: str) -> str:
        """Autoriza uma diária em que você é o proponente.

        Args:
            ref: diaria:<número>.
        """
        diaria = self._objeto(ref)
        return self._acao(self.balcao.autorizar_diaria(diaria))


class KitOrdenador(KitProponente):
    papel = "ordenador"
    cabecalho = "Itens aguardando sua decisão:"

    def funcoes(self):
        return [*super().funcoes(), self.autorizar_pagamento, self.recusar_pagamento]

    def processos_pendentes(self) -> list[Processo]:
        return [p for p in Processo.objects.filter(estado="a_pagar_enviado_autorizacao").order_by("pk")
                if "autorizar" in self.balcao.acoes_disponiveis(p)]

    def autorizar_pagamento(self, ref: str) -> str:
        """Autoriza o pagamento de um processo (Painel de Autorização).

        Args:
            ref: processo:<número>.
        """
        processo = self._objeto(ref)
        return self._acao(self.balcao.autorizar(processo))

    def recusar_pagamento(self, ref: str, justificativa: str) -> str:
        """Recusa a autorização e devolve o processo ao contas a pagar com uma pendência.

        Args:
            ref: processo:<número>.
            justificativa: O que está errado ou faltando, de forma objetiva (vira a pendência do processo; até 200
                caracteres, como na tela).
        """
        processo = self._objeto(ref)
        return self._acao(self.balcao.recusar_autorizacao(processo, justificativa))


# ======================================================= analista da prestação
class FerramentasDePrestacao:
    """Análise da prestação de contas da diária (analista sozinho ou dentro do contas a pagar)."""

    def prestacoes_pendentes(self) -> list[PrestacaoContasDiaria]:
        return [p for p in PrestacaoContasDiaria.objects.filter(estado=PrestacaoContasDiaria.ESTADO_ENCERRADA)
                .order_by("pk") if "aceitar" in self.balcao.acoes_disponiveis(p)]

    def pendencias_de_prestacao(self):
        return [(f"{ref_de(p)}@{p.estado}", f"{ref_de(p)}: prestação de contas da diária de {p.diaria.beneficiario}")
                for p in self.prestacoes_pendentes()]

    def ferramentas_de_prestacao(self):
        return [self.ver_prestacoes_para_analisar, self.aceitar_prestacao, self.devolver_prestacao]

    def ver_prestacoes_para_analisar(self) -> str:
        """Lista as prestações de contas de diária encerradas pelo beneficiário e aguardando sua análise."""
        return "\n".join(f"- prestacao:{p.pk}: diária {p.diaria.pk} de {p.diaria.beneficiario} — "
                         f"{p.diaria.cidade_destino}, {p.diaria.data_saida:%d/%m} a {p.diaria.data_retorno:%d/%m}"
                         for p in self.prestacoes_pendentes()) or "Nenhuma prestação aguardando análise."

    def aceitar_prestacao(self, ref: str) -> str:
        """Aceita a prestação de contas (a comprovação está suficiente).

        Args:
            ref: prestacao:<número>.
        """
        return self._acao(self.balcao.aceitar_prestacao(self._objeto(ref)))

    def devolver_prestacao(self, ref: str, justificativa: str) -> str:
        """Devolve a prestação ao beneficiário para correção.

        Args:
            ref: prestacao:<número>.
            justificativa: O que falta ou precisa ser corrigido (o beneficiário vê este texto).
        """
        return self._acao(self.balcao.devolver_prestacao(self._objeto(ref), justificativa))


class KitAnalistaPrestacao(FerramentasDePrestacao, Kit):
    papel = "analista_prestacao"
    cabecalho = "Prestações de contas de diária aguardando sua análise:"

    def funcoes(self):
        return [*self.ferramentas_de_prestacao(), *Kit.funcoes(self)]

    def refs_visiveis(self):
        return {ref_de(p) for p in self.prestacoes_pendentes()}

    def pendencias(self):
        return self.pendencias_de_prestacao()


# ============================================================= beneficiário
class KitBeneficiario(Kit):
    """Quem pede a diária (o próprio servidor ou a secretaria por ele) e presta contas depois da viagem."""

    papel = "beneficiario"

    cabecalho = "Sua situação:"

    def __init__(self, politica, casos_pedido: list[Caso], novos: list[Caso] = ()):
        self.casos_pedido = casos_pedido
        self.novos = list(novos)
        super().__init__(politica)
        # Casos das viagens da própria pessoa (para a prestação de contas), mesmo que outra pessoa tenha pedido.
        self.casos_viagem = []
        for d in Diaria.objects.filter(beneficiario__usuario=self.balcao.usuario):
            caso = self.ctx.acervo.casos.get(self.ctx.caso_da_ref.get(ref_de(d), ""))
            if caso is not None and caso not in self.casos_viagem:
                self.casos_viagem.append(caso)
        self.casos = list({c.id: c for c in [*casos_pedido, *self.casos_viagem]}.values())

    def funcoes(self):
        return [self.ler_caixa_postal, self.documentos_em_maos, self.ler_documento_em_maos, self.opcoes_do_formulario,
                self.pedir_diaria, self.pedir_reembolso_combustivel, self.anexar_documento_ao_pedido,
                self.solicitar_diaria, self.minhas_diarias, self.detalhar, self.anexar_comprovante_prestacao,
                self.preencher_relatorio_de_viagem, self.encerrar_prestacao, self.contatar, self.registrar_observacao]

    # -------------------------------------------------------------- apoio
    def _minhas(self):
        u = self.balcao.usuario
        return (Diaria.objects.filter(beneficiario__usuario=u) | Diaria.objects.filter(criado_por=u)).distinct()

    def refs_visiveis(self):
        return {ref_de(d) for d in self._minhas()}

    def _maos(self) -> dict[str, tuple[dict, Caso]]:
        """Documentos que a pessoa tem: os do pedido, os da volta (a partir da data) e os que recebeu."""
        docs = {}
        for caso in self.casos:
            for d in caso.dados.get("documentos_do_pedido", []):
                docs[d["arquivo"]] = (d, caso)
            depois = caso.dados.get("depois_da_viagem") or {}
            if depois and (not depois.get("data") or self.ctx.dia >= depois["data"]):
                for d in depois.get("documentos", []):
                    docs[d["arquivo"]] = (d, caso)
        for arquivo, (d, caso) in self.pol.recebidos.items():
            docs[arquivo] = (d, caso)
        return docs

    def _pdf(self, arquivo: str) -> tuple[bytes, Caso]:
        maos = self._maos()
        if arquivo not in maos:
            raise FileNotFoundError(f"Você não tem o arquivo {arquivo}. Seus documentos: {', '.join(maos) or 'nenhum'}")
        d, caso = maos[arquivo]
        return pdf_do_documento(d["modelo"], d.get("campos", {}), caso.id), caso

    def _pessoa(self, nome: str, opcoes, rotulo) -> object:
        alvo = _sem_acento(nome).strip()
        for o in opcoes:
            nomes = {_sem_acento(str(o)), _sem_acento(getattr(o, "username", "")),
                     _sem_acento(o.get_full_name()) if hasattr(o, "get_full_name") else ""}
            if alvo and alvo in nomes:
                return o
        raise ValueError(f"{rotulo} '{nome}' não está na lista do formulário. Opções: "
                         f"{'; '.join(str(getattr(o, 'get_full_name', lambda o=o: str(o))() or o) for o in opcoes)}")

    @staticmethod
    def _data(valor: str) -> dt.date:
        return dt.date.fromisoformat(valor.strip()[:10])

    def pendencias(self):
        itens = [(f"pedido:{c.id}@novo", f"chegou um pedido de diária ({c.titulo})" if c in self.novos
                  else f"o pedido de diária ({c.titulo}) ainda não foi cadastrado") for c in self.casos_pedido]
        for d in Diaria.objects.filter(beneficiario__usuario=self.balcao.usuario, estado=EstadoVerba.PAGA):
            prestacao = PrestacaoContasDiaria.objects.filter(diaria=d).first()
            if prestacao is not None and prestacao.estado != PrestacaoContasDiaria.ESTADO_ABERTA:
                continue
            caso = self.ctx.acervo.casos.get(self.ctx.caso_da_ref.get(ref_de(d), ""))
            depois = (caso.dados.get("depois_da_viagem") if caso else None) or {}
            if depois.get("data") and self.ctx.dia < depois["data"]:
                continue
            if self.ctx.dia <= d.data_retorno:  # a viagem ainda não terminou (C12 dizia que sim)
                continue
            estado = prestacao.estado if prestacao else "sem_prestacao"
            ultima = TransicaoRegistro.objects.filter(
                content_type=ContentType.objects.get_for_model(prestacao), object_id=prestacao.pk,
            ).order_by("-pk").values_list("pk", flat=True).first() if prestacao else None
            itens.append((f"{ref_de(d)}@{estado}{ultima or ''}",
                          f"a diária {ref_de(d)} foi paga e a viagem já terminou: falta a prestação de contas"
                          if prestacao is None or not prestacao.documentos.exists() else
                          f"a prestação de contas da diária {ref_de(d)} está aberta com você"))
        return itens

    def depois_da_conversa(self, chaves):
        for c in chaves:
            if c.startswith("pedido:") and _ref(c).split(":")[1] in self.ctx.refs_do_caso:
                self.decididos.add(_ref(c))

    def novidades_fora_do_sistema(self) -> str:
        # Os papéis da volta da viagem aparecem numa data: a caixa e os arquivos em mãos mudam com ela.
        return "\n".join([super().novidades_fora_do_sistema(), self.ler_caixa_postal(), self.documentos_em_maos()])

    # -------------------------------------------------------- ferramentas
    def ler_caixa_postal(self) -> str:
        """Lê os pedidos e mensagens que chegaram para você (e-mail, protocolo, avisos)."""
        linhas = []
        for caso in self.casos_pedido:
            chegada = caso.chegada
            linhas.append(f"[{caso.data_chegada:%d/%m/%Y}, {chegada.get('canal', '')}] {chegada.get('mensagem', '')}")
            pedido = caso.dados.get("pedido") or {}
            for t in pedido.get("trechos", []):
                linhas.append(f"   anotação: {t['origem']} → {t['destino']} em {t['data']:%d/%m/%Y} ({t.get('meio', '')})")
            if pedido.get("motivo"):
                linhas.append(f"   motivo: {pedido['motivo']}")
            if pedido.get("proponente"):
                pessoa = self.ctx.acervo.pessoas.get(pedido["proponente"], {})
                linhas.append(f"   proponente combinado: {pessoa.get('nome', pedido['proponente'])}")
        for caso in self.casos_viagem:
            depois = caso.dados.get("depois_da_viagem") or {}
            if depois.get("observacao_do_beneficiario") and (not depois.get("data") or self.ctx.dia >= depois["data"]):
                linhas.append(f"[sua anotação depois da viagem — {caso.titulo}] {depois['observacao_do_beneficiario']}")
        for msg in self.pol.mensagens_recebidas:
            linhas.append(f"[resposta] {msg}")
        return "\n".join(linhas) or "Caixa postal vazia."

    def documentos_em_maos(self) -> str:
        """Lista os arquivos (PDF) que você tem para anexar."""
        return "\n".join(f"- {arquivo}: {d['modelo']}" for arquivo, (d, _) in self._maos().items()) or "Nenhum."

    def ler_documento_em_maos(self, arquivo: str) -> str:
        """Lê o texto de um arquivo que você tem.

        Args:
            arquivo: Nome do arquivo, como em documentos_em_maos.
        """
        return _texto_pdf(self._pdf(arquivo)[0])[:6000]

    def opcoes_do_formulario(self) -> str:
        """Mostra as opções das listas do formulário de diária: beneficiários, proponentes, meios de transporte
        e tipos de documento aceitos nos anexos."""
        form = DiariaForm()
        beneficiarios = [str(c) for c in form.fields["beneficiario"].queryset[:60]]
        proponentes = [u.get_full_name() or u.username for u in usuarios_proponentes()]
        meios = list(MeiosDeTransporte.objects.filter(is_active=True).values_list("meio_de_transporte", flat=True))
        return json.dumps({"beneficiarios": beneficiarios, "proponentes": proponentes, "meios_de_transporte": meios,
                           "tipos_de_documento": tipos_documento_verbas()}, ensure_ascii=False, indent=1)

    def pedir_diaria(self, beneficiario: str, proponente: str, cidade_origem: str, cidade_destino: str,
                     data_saida: str, data_retorno: str, meio_de_transporte: str, objetivo: str,
                     fora_da_jurisdicao: bool = False) -> str:
        """Cadastra a diária (fica em rascunho até você solicitar).

        Args:
            beneficiario: Nome de quem viaja, como na lista do formulário.
            proponente: Nome de quem autoriza a diária, como na lista do formulário.
            cidade_origem: Cidade de partida.
            cidade_destino: Cidade(s) de destino, separadas por vírgula.
            data_saida: Data de saída (AAAA-MM-DD).
            data_retorno: Data de retorno (AAAA-MM-DD).
            meio_de_transporte: Como na lista do formulário.
            objetivo: Motivo da viagem.
            fora_da_jurisdicao: Marque se algum destino fica fora da jurisdição do órgão.
        """
        form = DiariaForm()
        credor = self._pessoa(beneficiario, list(form.fields["beneficiario"].queryset), "Beneficiário")
        prop = self._pessoa(proponente, list(usuarios_proponentes()), "Proponente")
        meio = MeiosDeTransporte.objects.filter(is_active=True, meio_de_transporte__iexact=meio_de_transporte.strip()).first()
        if meio is None:
            return f"Meio de transporte '{meio_de_transporte}' não está na lista do formulário."
        r = self.balcao.cadastrar_diaria(
            beneficiario=credor, proponente=prop, data_solicitacao=self.ctx.dia, saida=self._data(data_saida),
            retorno=self._data(data_retorno), origem=cidade_origem, destino=cidade_destino, objetivo=objetivo,
            meio=meio, fora_da_jurisdicao=fora_da_jurisdicao)
        caso = self._caso_do_beneficiario(credor)
        if r.ok and r.ref and caso:
            self.ctx.vincular_ref(caso, objeto_da_ref(r.ref))
        r.dados["caso"] = caso.id if caso else ""
        return self._acao(r)

    def _caso_do_beneficiario(self, credor) -> Caso | None:
        for caso in self.casos_pedido:
            if self.ctx.mundo.credores.get(caso.dados.get("beneficiario")) == credor:
                return caso
        return self.casos_pedido[0] if len(self.casos_pedido) == 1 else None

    def pedir_reembolso_combustivel(self, ref: str, trechos: list[dict]) -> str:
        """Pede reembolso de combustível junto com a diária, para os trechos feitos com veículo próprio.

        Args:
            ref: diaria:<número>.
            trechos: Lista de trechos, cada um {"origem": ..., "destino": ..., "data": "AAAA-MM-DD"}.
        """
        diaria = self._objeto(ref)
        r = self.balcao.pedir_reembolso(diaria, [{"origem": t["origem"], "destino": t["destino"],
                                                  "data": self._data(t["data"])} for t in trechos])
        caso = self.ctx.acervo.casos.get(self.ctx.caso_da_ref.get(ref, ""))
        if r.ok and r.ref and caso:
            self.ctx.vincular_ref(caso, objeto_da_ref(r.ref))
        return self._acao(r, ref)

    def anexar_documento_ao_pedido(self, ref: str, arquivo: str, tipo_documento: str) -> str:
        """Anexa um arquivo à solicitação da diária (enquanto ela está em rascunho).

        Args:
            ref: diaria:<número>.
            arquivo: Nome do arquivo que você tem.
            tipo_documento: Tipo de documento, como na lista do formulário.
        """
        diaria = self._objeto(ref)
        conteudo, _ = self._pdf(arquivo)
        return self._acao(self.balcao.anexar_documentos_diaria(diaria, [(tipo_documento, arquivo, conteudo)]))

    def solicitar_diaria(self, ref: str) -> str:
        """Envia a diária para o proponente autorizar.

        Args:
            ref: diaria:<número>.
        """
        return self._acao(self.balcao.solicitar_diaria(self._objeto(ref)))

    def minhas_diarias(self) -> str:
        """Lista as diárias que você pediu ou em que é o beneficiário, com a situação e a prestação de contas."""
        linhas = []
        for d in self._minhas().order_by("pk"):
            prestacao = PrestacaoContasDiaria.objects.filter(diaria=d).first()
            extra = ""
            if d.estado == EstadoVerba.PAGA:
                extra = (f"; prestação de contas: {prestacao.rotulo_estado}" if prestacao else
                         "; prestação de contas: ainda não aberta (abre quando você anexar o primeiro comprovante)")
                if prestacao and prestacao.estado == PrestacaoContasDiaria.ESTADO_ABERTA:
                    devolucao = TransicaoRegistro.objects.filter(
                        content_type=ContentType.objects.get_for_model(prestacao), object_id=prestacao.pk,
                        transicao="devolver_para_correcao").order_by("-criado_em", "-pk").first()
                    if devolucao:
                        extra += f' — DEVOLVIDA PARA CORREÇÃO: "{devolucao.justificativa}"'
            linhas.append(f"- diaria:{d.pk}: {d.cidade_destino}, {d.data_saida:%d/%m} a {d.data_retorno:%d/%m} — "
                          f"{d.rotulo_estado}{extra}")
        return "\n".join(linhas) or "Nenhuma diária."

    def anexar_comprovante_prestacao(self, ref: str, arquivo: str, tipo_documento: str) -> str:
        """Anexa um comprovante na prestação de contas da diária (depois de paga).

        Args:
            ref: diaria:<número>.
            arquivo: Nome do arquivo que você tem.
            tipo_documento: Tipo de documento, como na lista do formulário.
        """
        diaria = self._objeto(ref)
        conteudo, _ = self._pdf(arquivo)
        return self._acao(self.balcao.anexar_comprovantes_prestacao(diaria, [(tipo_documento, arquivo, conteudo)]),
                          ref, decide=False)

    def preencher_relatorio_de_viagem(self, ref: str, atividades_por_dia: dict[str, str]) -> str:
        """Baixa o modelo de relatório de viagem da tela da prestação (já vem com os dados da diária), escreve as
        atividades de cada dia, assina e anexa na prestação como RELATÓRIO DE VIAGEM.

        Args:
            ref: diaria:<número>.
            atividades_por_dia: O que você fez em cada dia da viagem, por data (AAAA-MM-DD → texto).
        """
        from apps.verbas_indenizatorias.pdf_generators import RelatorioViagemDocument

        diaria = self._objeto(ref)
        problema = self.balcao.modelo_relatorio_viagem_disponivel(diaria)
        if problema:
            return f"Não deu para baixar o modelo: {problema}."
        atividades = {str(k)[:10]: str(v) for k, v in (atividades_por_dia or {}).items() if str(v).strip()}
        if not atividades:
            return "Escreva as atividades de ao menos um dia antes de anexar."
        conteudo = RelatorioViagemDocument(diaria, atividades=atividades).generate()
        return self._acao(self.balcao.anexar_comprovantes_prestacao(
            diaria, [("RELATÓRIO DE VIAGEM", f"relatorio_viagem_diaria_{diaria.pk}.pdf", conteudo)]), ref, decide=False)

    def encerrar_prestacao(self, ref: str) -> str:
        """Encerra a prestação de contas e a envia para análise.

        Args:
            ref: diaria:<número>.
        """
        diaria = self._objeto(ref)
        if not PrestacaoContasDiaria.objects.filter(diaria=diaria).exists():
            return "A prestação ainda não foi aberta: anexe ao menos um comprovante antes."
        return self._acao(self.balcao.encerrar_prestacao(diaria), ref)

    def contatar(self, quem: str, assunto: str) -> str:
        """Fala com alguém de fora do sistema (secretaria, empresa, colega) por e-mail ou telefone.

        Args:
            quem: Com quem você fala (ex.: secretaria, empresa de ônibus).
            assunto: O que você pede.
        """
        respostas = responder_contato(self.casos, quem, assunto, contatos_atendidos(self.pol))
        if respostas:
            textos = []
            for caso, contato, _gatilho, resposta in respostas:
                texto = f"{contato}: {resposta.get('resposta', '')}"
                anexo = resposta.get("anexo")
                if anexo:
                    self.pol.recebidos[anexo["arquivo"]] = (anexo, caso)
                    texto += f" (arquivo recebido: {anexo['arquivo']})"
                self.pol.mensagens_recebidas.append(texto)
                textos.append(texto)
            texto = " | ".join(textos)
            self.ctx.achado("contato_externo", f"{self.balcao.chave} pediu a {quem}: {assunto} → {texto}", caso.id,
                            agente=self.balcao.chave)
            return texto
        return f"{quem} não respondeu ao pedido."


# ============================================================ execução
def persona(ctx, papel: str, pessoa_chave: str) -> str:
    """Persona do papel + o manual do setor (regras do órgão já decididas, comuns a todos os agentes)."""
    caminho = ctx.acervo.raiz / "personas" / f"{papel}.md"
    texto = caminho.read_text(encoding="utf-8")
    manual = ctx.acervo.raiz / "manual_do_setor.md"
    if manual.exists():
        texto = texto.rstrip() + "\n\n" + manual.read_text(encoding="utf-8")
    pessoa = ctx.acervo.pessoas.get(pessoa_chave, {})
    orgao = ctx.acervo.orgao
    return (texto.replace("{nome}", pessoa.get("nome", pessoa_chave)).replace("{cargo}", pessoa.get("cargo", ""))
            .replace("{orgao}", orgao.get("sigla") or orgao.get("nome", "")))


def _conversar(politica, kit: Kit, pedido: str):
    ctx = politica.ctx
    ctx.ia.conversar(kit.papel, politica.balcao.chave, ctx.dia, persona(ctx, kit.papel, politica.balcao.chave),
                     pedido, kit)
    return kit.resultados


def _ref(chave: str) -> str:
    return chave.split("@", 1)[0]


def _tentativas(politica, chaves: list[str]) -> list[str]:
    """Itens (em cada etapa) que ainda valem uma conversa: o agente não ficou indeciso vezes demais."""
    contagem, total = politica.conversas_sem_decisao, politica.conversas_por_item
    return [c for c in chaves if contagem.get(c, 0) < MAX_CONVERSAS_SEM_DECISAO
            and total.get(c, 0) < MAX_CONVERSAS_POR_ITEM]


def _contar(politica, chaves: list[str], kit: Kit):
    for c in chaves:
        politica.conversas_por_item[c] = politica.conversas_por_item.get(c, 0) + 1
        if politica.conversas_por_item[c] == MAX_CONVERSAS_POR_ITEM:
            politica.ctx.achado("agente_sem_decisao", f"{politica.balcao.chave} já tratou {_ref(c)} na mesma etapa "
                                f"em {MAX_CONVERSAS_POR_ITEM} expedientes; o item sai da caixa do agente nesta rodada",
                                kit._caso(_ref(c)), _ref(c), politica.balcao.chave)
        if _ref(c) in kit.decididos:
            politica.conversas_sem_decisao.pop(c, None)
        else:
            politica.conversas_sem_decisao[c] = politica.conversas_sem_decisao.get(c, 0) + 1
            if politica.conversas_sem_decisao[c] == MAX_CONVERSAS_SEM_DECISAO:
                politica.ctx.achado("agente_sem_decisao", f"{politica.balcao.chave} deixou {_ref(c)} sem decisão em "
                                    f"{MAX_CONVERSAS_SEM_DECISAO} expedientes", kit._caso(_ref(c)), _ref(c),
                                    politica.balcao.chave)


def _retrato(kit: Kit, pendencias: list[tuple[str, str]]) -> str:
    """Resumo (hash) de tudo o que o agente veria hoje sobre os seus itens: as chaves da fila (item, etapa e o
    que bloqueia), a tela de cada item (estado, documentos, tramitação) e o que chegou fora do sistema. Sem a
    data do dia nem o texto da linha ("chegou" vira "ainda não foi cadastrado" sem nada ter mudado)."""
    partes = sorted(c for c, _ in pendencias)
    for ref in sorted({_ref(c) for c, _ in pendencias}):
        try:
            partes.append(kit.detalhar(ref))
        except Exception as exc:  # noqa: BLE001 - refs como pedido:C09 não têm tela; o nome basta
            partes.append(f"{ref}: {type(exc).__name__}")
    partes.append(kit.novidades_fora_do_sistema())
    return hashlib.sha256("\n".join(partes).encode("utf-8")).hexdigest()


def executar(politica, kit: Kit) -> list[Resultado]:
    """Conversa do dia: só quando há item pendente (em etapa ainda não esgotada) para o papel e, se a rodada
    pula expedientes ociosos (padrão), quando algo mudou desde o início da última conversa deste agente. O
    agente que olhou a fila e não mexeu em nada era chamado de novo no dia seguinte para ver a mesma coisa e
    chegar à mesma conclusão; se ele mexeu em algo (ou alguém mexeu), o retrato muda e ele volta a ser chamado."""
    ia = politica.ctx.ia
    pendencias = kit.pendencias()
    vivas = _tentativas(politica, [c for c, _ in pendencias])
    if not vivas:
        return []
    linhas = [(c, m) for c, m in pendencias if c in vivas]
    if getattr(ia, "pular_sem_novidade", False):
        retrato = _retrato(kit, linhas)
        if retrato == getattr(politica, "retrato_ia", None):
            ia.pular(kit.papel, politica.balcao.chave, politica.ctx.dia)
            return []
        politica.retrato_ia = retrato
    pedido = f"Hoje é {politica.ctx.dia:%d/%m/%Y}. {kit.cabecalho}\n" + "\n".join(f"- {m}" for _, m in linhas)
    anterior = getattr(politica, "ultima_resposta", None)
    if anterior and anterior[1]:
        # Memória entre expedientes: o que o próprio agente concluiu da última vez (antes ele relia tudo).
        pedido += (f"\n\nSeu resumo no fim do último expediente ({anterior[0]:%d/%m/%Y}):\n"
                   f"{anterior[1][:RESUMO_ANTERIOR_MAX]}")
    resultados = _conversar(politica, kit, pedido)
    if kit.conversa is not None:
        politica.ultima_resposta = (politica.ctx.dia, kit.conversa.resposta)
    kit.depois_da_conversa(vivas)
    _contar(politica, vivas, kit)
    return resultados


def trabalho_do_ordenador(politica) -> list[Resultado]:
    return executar(politica, KitOrdenador(politica))


def trabalho_do_proponente(politica) -> list[Resultado]:
    return executar(politica, KitProponente(politica))


def trabalho_do_analista(politica) -> list[Resultado]:
    return executar(politica, KitAnalistaPrestacao(politica))


def trabalho_do_beneficiario(politica, casos_novos: list[Caso]) -> list[Resultado]:
    """Chamado todo dia; conversa só quando chega pedido de diária ou há prestação de contas a fazer."""
    politica.casos_de_verbas.extend(casos_novos)
    pendentes = [c for c in politica.casos_de_verbas if c.id not in politica.ctx.refs_do_caso]
    return executar(politica, KitBeneficiario(politica, pendentes, novos=casos_novos))
