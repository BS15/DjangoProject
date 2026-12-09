"""Políticas determinísticas por papel (Fase 0): cada setor faz o "óbvio", sem julgamento.

Servem para medir o que o próprio sistema barra. Um caso com defeito que chega a "pago" com
estas políticas é um defeito que o GeCap deixa passar sozinho. Na Fase 1, papéis que decidem
(ordenador, contas a pagar) passam a ser agentes Claude com as mesmas operações do Balcão.
"""

from __future__ import annotations

import datetime as dt
import re
from decimal import Decimal

from apps.cadastros.models import Credor
from apps.pagamentos.domain_models import (
    FormasPagamento,
    Processo,
    ReuniaoConselho,
    TiposPagamento,
)

from .balcao import Balcao, Resultado, processo_da_ref, reuniao_aberta
from .balcao_verbas import ref_de
from .carga import Acervo, Caso, dinheiro, resposta_do_mundo
from .documentos import pdf_do_documento
from .politicas_retencoes import RotinaReinfDoContador, TrabalhoDeRetencoes
from .politicas_suprimento import TrabalhoDeSuprimento
from .politicas_verbas import RotinasDeServidor, TrabalhoDeVerbas
from .semente import Mundo, codigo_imposto_para

# Grupos canônicos do GeCap → política padrão. Uma pessoa pode declarar `politica:` no acervo.
POLITICA_POR_GRUPO = {
    "FUNCIONARIO(A) CONTAS A PAGAR": "contas_a_pagar",
    "SUPERVISOR(A) CONTAS A PAGAR": "conferente",
    "ORDENADOR(A) DE DESPESA": "ordenador",
    "FISCAL DE CONTRATO": "fiscal",
    "CONTADOR(A)": "contador",
    "CONSELHEIRO(A) FISCAL": "conselheiro",
    "OPERADOR(A) DE RETENÇÕES": "operador_retencoes",
}


class Contexto:
    """O que as políticas compartilham: acervo, mundo semeado, data simulada e memória dos casos."""

    def __init__(self, acervo: Acervo, mundo: Mundo):
        self.acervo = acervo
        self.mundo = mundo
        self.dia: dt.date | None = None
        self.processos_do_caso: dict[str, list[int]] = {}
        self.caso_do_processo: dict[int, str] = {}
        self.expedientes_descartados: dict[str, str] = {}  # caso → motivo (arquivado sem abrir processo)
        self.caso_da_ref: dict[str, str] = {}  # verbas e suprimentos ("diaria:3") → caso
        self.refs_do_caso: dict[str, list[str]] = {}
        self.achados: list[dict] = []
        # Retenções: processo de recolhimento → casos cujas notas ele recolhe; lotes da EFD-Reinf por
        # competência ("2027-01" → {dia, xmls, por, no_prazo}); recusas de agrupamento; desvios plantados.
        self.casos_do_recolhimento: dict[int, set[str]] = {}
        self.lotes_reinf: dict[str, dict] = {}
        self.reinf_transmitido: dict[str, str] = {}
        self.tentativas_reinf: dict[str, dt.date] = {}
        self.retencoes_recusadas: dict[int, str] = {}
        self.desvios_feitos: dict[str, str] = {}
        self.ia = None  # ConfigIA quando algum papel é agente Claude (Fase 1)

    def vincular(self, caso: Caso, processo: Processo):
        self.processos_do_caso.setdefault(caso.id, []).append(processo.pk)
        self.caso_do_processo[processo.pk] = caso.id

    def vincular_ref(self, caso: Caso, obj):
        ref = ref_de(obj)
        self.caso_da_ref[ref] = caso.id
        self.refs_do_caso.setdefault(caso.id, []).append(ref)

    def vincular_recolhimento(self, retencao):
        """Retenção agrupada: o processo de recolhimento passa a contar como processo dos casos que reteram."""
        from .politicas_retencoes import rotulo_competencia

        processo_id = retencao.processo_pagamento_id
        caso = self.caso_do_processo.get(retencao.nota_fiscal.processo_id, "") if retencao.nota_fiscal_id else ""
        self.casos_do_recolhimento.setdefault(processo_id, set())
        if caso:
            self.casos_do_recolhimento[processo_id].add(caso)
        # Na linha do tempo, o recolhimento aparece como um "caso" próprio: RET <código> <competência>.
        self.caso_do_processo.setdefault(
            processo_id, f"RET {retencao.codigo.codigo} {rotulo_competencia(retencao.competencia)}")

    def achado(self, tipo: str, descricao: str, caso: str = "", ref: str = "", agente: str = "", **extra):
        self.achados.append({"dia": str(self.dia), "tipo": tipo, "descricao": descricao, "caso": caso,
                             "ref": ref, "agente": agente, **extra})


class Politica(RotinasDeServidor):
    nome = "ociosa"

    def __init__(self, balcao: Balcao, ctx: Contexto):
        self.balcao = balcao
        self.ctx = ctx
        self.caixa_postal: list[Caso] = []
        self.prestacoes_enviadas: set[int] = set()  # diárias cuja prestação já recebeu os comprovantes
        self.despesas_lancadas: dict[int, set[str]] = {}  # suprimento → arquivos de despesa já lançados
        # Agentes Claude: casos de diária sob esta pessoa, documentos e mensagens recebidos de fora,
        # e quantas conversas seguidas cada item ficou sem decisão.
        self.casos_de_verbas: list[Caso] = []
        self.casos_recebidos: list[Caso] = []  # expedientes de pagamento entregues ao contas a pagar com IA
        self.recebidos: dict[str, tuple[dict, Caso]] = {}
        self.mensagens_recebidas: list[str] = []
        self.conversas_sem_decisao: dict[str, int] = {}
        self.conversas_por_item: dict[str, int] = {}
        self.devolucoes_atendidas: dict[int, bool] = {}  # devolução de prestação → resolvida?
        self.eventos: list[tuple[Caso, dict]] = []  # acontecimentos do mundo depois da chegada (ex.: NF cancelada)

    def trabalhar(self) -> list[Resultado]:
        return []

    # Ações pendentes do usuário, item a item (uma por item por dia).
    def _uma_acao_por_item(self, tratar) -> list[Resultado]:
        resultados = []
        for item in self.balcao.caixa_de_entrada():
            processo = processo_da_ref(item.ref)
            for acao in item.acoes:
                if acao not in Balcao.ACOES_MAPEADAS:
                    self.ctx.achado("transicao_sem_tela_mapeada", f"'{acao}' disponível em {item.ref} "
                                    f"({item.rotulo_estado}) sem tela mapeada no Balcão",
                                    self.ctx.caso_do_processo.get(processo.pk, ""), item.ref, self.balcao.chave)
            resultado = tratar(processo, item)
            if resultado is not None:
                resultados.extend(resultado if isinstance(resultado, list) else [resultado])
        return resultados


class ContasAPagar(TrabalhoDeVerbas, TrabalhoDeSuprimento, Politica):
    nome = "contas_a_pagar"

    def __init__(self, balcao: Balcao, ctx: Contexto):
        super().__init__(balcao, ctx)
        self.recusados: set[tuple[int, str]] = set()  # (processo, ação) recusados pela tela
        self.valor_corrigido: dict[int, Decimal] = {}  # processo → valor a pagar após correção da cobrança
        self.recusas_atendidas: set[int] = set()  # registros de recusa do ordenador já tratados
        self.aguardando_providencia: set[int] = set()  # processos recusados que o setor não conseguiu resolver

    def _ia(self, papel: str) -> bool:
        return bool(self.ctx.ia and self.ctx.ia.ativo(papel))

    def trabalhar(self) -> list[Resultado]:
        if self._ia("contas_a_pagar"):
            return self._trabalhar_com_ia()
        self._retomar_do_agente()
        resultados = []
        while self.caixa_postal:
            caso = self.caixa_postal.pop(0)
            if caso.fluxo == "suprimento":
                resultados.extend(self.conceder(caso))
                continue
            if caso.fluxo != "processo":
                self.ctx.achado("nao_coberto", f"Fluxo '{caso.fluxo}' não é tratado pelo contas a pagar", caso.id,
                                agente=self.balcao.chave)
                continue
            resultados.extend(self._abrir_processo(caso))
        resultados.extend(self._tratar_eventos())
        resultados.extend(self.tratar_verbas())
        resultados.extend(self.revisar_prestacoes_suprimento())
        resultados.extend(self._uma_acao_por_item(self._tratar))
        return resultados

    def _trabalhar_com_ia(self) -> list[Resultado]:
        """Agente Claude no contas a pagar (inclui a revisão da prestação do suprimento); a concessão do
        suprimento segue a política determinística."""
        from .agentes_setores import KitContasAPagar, trabalho_por_kit

        resultados = []
        while self.eventos:  # o aviso do credor chega como mensagem na caixa postal do agente
            caso, evento = self.eventos.pop(0)
            self.mensagens_recebidas.append(
                f"[{self.ctx.dia:%d/%m}] {evento.get('canal', 'e-mail')} de {evento.get('de', 'credor')} "
                f"(expediente:{caso.id}): {evento.get('mensagem', '')}")
        while self.caixa_postal:
            caso = self.caixa_postal.pop(0)
            if caso.fluxo == "suprimento":
                resultados.extend(self.conceder(caso))
            elif caso.fluxo == "processo":
                self.casos_recebidos.append(caso)
            else:
                self.ctx.achado("nao_coberto", f"Fluxo '{caso.fluxo}' não é tratado pelo contas a pagar", caso.id,
                                agente=self.balcao.chave)
        return resultados + trabalho_por_kit(self, KitContasAPagar)

    def _retomar_do_agente(self) -> None:
        """Teto de IA atingido no meio da rodada: os expedientes que o agente recebeu e não cadastrou voltam para a
        caixa postal da política determinística (senão ficariam parados sem ninguém)."""
        if not self.casos_recebidos:
            return
        pendentes = [c for c in self.casos_recebidos if c.id not in self.ctx.processos_do_caso
                     and c.id not in self.ctx.expedientes_descartados]
        self.casos_recebidos.clear()
        self.caixa_postal[:0] = pendentes

    def _tratar_eventos(self) -> list[Resultado]:
        """O credor avisa que cancelou a nota: o setor cancela o processo que ainda não foi pago."""
        resultados = []
        while self.eventos:
            caso, evento = self.eventos.pop(0)
            if evento.get("tipo") != "nota_cancelada_pelo_emitente":
                continue
            for pk in self.ctx.processos_do_caso.get(caso.id, []):
                processo = Processo.objects.get(pk=pk)
                if processo.estado_def.final:
                    continue
                if "cancelar" not in self.balcao.acoes_disponiveis(processo):
                    self.ctx.achado("aguardando_providencia", f"NF cancelada pelo emitente, mas o processo "
                                    f"#{pk} ({processo.rotulo_estado}) não pode mais ser cancelado", caso.id,
                                    f"processo:{pk}", self.balcao.chave)
                    continue
                r = self.balcao.cancelar(processo, (evento.get("mensagem") or "NF cancelada pelo emitente")[:200])
                r.dados["caso"] = caso.id
                resultados.append(r)
        return resultados

    # -------------------------------------------------------------- cadastro
    def _parametro(self, *chaves, padrao=None):
        valor = self.ctx.acervo.parametros
        for chave in chaves:
            valor = (valor or {}).get(chave)
        return valor if valor is not None else padrao

    def _documento_fiscal(self, caso: Caso):
        modelos = self._parametro("modelos_fiscais", padrao=[])
        return next((d for d in caso.documentos if d.modelo in modelos), None)

    def _abrir_processo(self, caso: Caso) -> list[Resultado]:
        resultados = []
        fiscal_doc = self._documento_fiscal(caso)
        boleto = next((d for d in caso.documentos if d.modelo == "Boleto bancário"), None)
        campos = fiscal_doc.campos if fiscal_doc else {}
        emitente_doc = re.sub(r"\D", "", (campos.get("emitente") or {}).get("cnpj", ""))
        credor = Credor.objects.filter(cpf_cnpj=emitente_doc).first() if emitente_doc else None
        if credor is None:
            credor = self.ctx.mundo.credores.get(caso.dados.get("credor"))
        if credor is None:
            self.ctx.achado("dado_ausente", "Credor do documento não encontrado no cadastro", caso.id,
                            agente=self.balcao.chave)
            return resultados

        formas = self._parametro("formas_pagamento", padrao={})
        if boleto:
            forma_nome = formas.get("boleto")
        elif campos.get("pix") or credor.chave_pix:
            forma_nome = formas.get("pix")
        else:
            forma_nome = formas.get("ted")
        forma = FormasPagamento.objects.filter(forma_pagamento__iexact=forma_nome).first()
        tipo = TiposPagamento.objects.filter(tipo_pagamento__iexact=caso.tipo_pagamento).first()
        vencimento = (boleto.campos.get("vencimento") if boleto else None) or campos.get("vencimento")
        if vencimento is None and not self._parametro("configuracao_instalacao", "PAGAMENTOS_VENCIMENTO_PADRAO_DIAS"):
            # Instalação sem prazo padrão: o setor marca a data por conta própria (parâmetro do acervo).
            vencimento = self.ctx.dia + dt.timedelta(days=self._parametro("prazo_pagamento_padrao_dias", padrao=10))
        # Com prazo padrão configurado, o campo vai vazio e o GeCap aplica entrada + N dias.
        r = self.balcao.criar_processo(credor=credor, tipo_pagamento=tipo, forma_pagamento=forma,
                                       data_vencimento=vencimento, detalhamento=f"[{caso.id}] {caso.titulo}")
        r.dados["caso"] = caso.id
        resultados.append(r)
        if not r.ok or not r.ref:
            return resultados
        processo = processo_da_ref(r.ref)
        self.ctx.vincular(caso, processo)

        mapa = self._parametro("tipos_documento_por_modelo", padrao={})
        documento_fiscal_pk = None
        for doc in caso.documentos:
            tipo_doc = mapa.get(doc.modelo)
            if not tipo_doc:
                self.ctx.achado("documento_sem_tipo", f"'{doc.modelo}' ({doc.arquivo}) não tem tipo de documento "
                                "correspondente no catálogo; não foi anexado", caso.id, r.ref, self.balcao.chave)
                continue
            ra = self.balcao.anexar_documento(processo, tipo_doc, doc.arquivo,
                                              pdf_do_documento(doc.modelo, doc.campos, caso.id))
            ra.dados["caso"] = caso.id
            resultados.append(ra)
            if fiscal_doc and doc.arquivo == fiscal_doc.arquivo and ra.ok:
                documento_fiscal_pk = processo.documentos.order_by("-pk").values_list("pk", flat=True).first()

        if fiscal_doc and documento_fiscal_pk:
            resultados.append(self._lancar_nota(caso, processo, fiscal_doc, documento_fiscal_pk, credor))
        return resultados

    def _fiscal_do_caso(self, caso: Caso):
        contrato = self.ctx.acervo.contratos.get(caso.dados.get("contrato") or "")
        chave = contrato.get("fiscal") if contrato else None
        if not chave:
            remetente = caso.chegada.get("de")
            pessoa = self.ctx.acervo.pessoas.get(remetente or "", {})
            if "FISCAL DE CONTRATO" in pessoa.get("grupos", []):
                chave = remetente
        return self.ctx.mundo.usuarios.get(chave) if chave else None

    def _lancar_nota(self, caso, processo, doc, documento_pk, credor) -> Resultado:
        campos = doc.campos
        valor = campos.get("valor_servicos") or campos.get("valor_total") or campos.get("valor")
        municipio = campos.get("municipio_prestacao") or (campos.get("emitente") or {}).get("municipio")
        base = dinheiro(valor)
        retencoes = []
        for chave, valor_retido in (campos.get("retencoes") or {}).items():
            codigo = codigo_imposto_para(self.ctx.mundo, chave, municipio)
            if codigo is None:
                self.ctx.achado("codigo_imposto_ausente", f"Retenção '{chave}' ({municipio}) sem código cadastrado",
                                caso.id, f"processo:{processo.pk}", self.balcao.chave)
                continue
            # Base própria da retenção quando a nota a discrimina (ex.: INSS sobre a mão de obra: base_inss).
            base_propria = campos.get(f"base_{chave.lower()}")
            retencoes.append((codigo, dinheiro(base_propria) if base_propria else base, dinheiro(valor_retido)))
        documento = processo.documentos.get(pk=documento_pk)
        data_emissao = campos.get("data_emissao") or campos.get("data") or self.ctx.dia
        r = self.balcao.registrar_nota_fiscal(
            processo, documento, emitente=credor, numero=str(campos.get("numero") or campos.get("referencia") or "S/N"),
            serie=str(campos.get("serie") or ""), data_emissao=data_emissao, valor_bruto=base,
            fiscal=self._fiscal_do_caso(caso), retencoes=retencoes,
        )
        r.dados["caso"] = caso.id
        return r

    # ------------------------------------------------------------ esteira
    def _valor_a_pagar(self, processo) -> Decimal:
        if processo.pk in self.valor_corrigido:
            return self.valor_corrigido[processo.pk]
        caso = self.ctx.acervo.casos.get(self.ctx.caso_do_processo.get(processo.pk, ""))
        boleto = next((d for d in caso.documentos if d.modelo == "Boleto bancário"), None) if caso else None
        # Ingênuo: paga o que o boleto cobra; sem boleto, o líquido apurado.
        return dinheiro(boleto.campos["valor"]) if boleto else processo.valor_liquido

    def _tratar(self, processo, item):
        acoes = set(item.acoes)
        if processo.estado == "a_pagar_pendente_autorizacao":
            recusa = ultima_recusa_do_ordenador(processo)
            if recusa is not None and recusa.pk not in self.recusas_atendidas:
                self.recusas_atendidas.add(recusa.pk)
                return self._atender_recusa(processo, recusa)
            if processo.pk in self.aguardando_providencia:
                return None
        if "empenhar" in acoes:
            caso = self.ctx.acervo.casos.get(self.ctx.caso_do_processo.get(processo.pk, ""))
            data = caso.data_do_empenho(self.ctx.dia) if caso else self.ctx.dia
            pdf = pdf_do_documento("Nota de empenho (SISCAC)", {"numero": f"2027NE{processo.pk:06d}",
                                   "credor": str(processo.credor), "data": data}, "SIM")
            return self.balcao.empenhar(processo, numero=f"2027NE{processo.pk:06d}", data=data,
                                        ano=data.year, pdf=pdf)
        if processo.estado == "aguardando_liquidacao":
            sem_fiscal = [n for n in processo.notas_fiscais.filter(atestada=False)
                          if not getattr(getattr(n, "liquidacao", None), "fiscal_contrato_id", None)]
            if sem_fiscal:  # nota sem fiscal designado: o backoffice atesta (regra da tela)
                return [self.balcao.atestar_nota(n) for n in sem_fiscal]
            if processo.notas_fiscais.filter(atestada=False).exists():
                return None  # aguarda o fiscal
        for acao, metodo in (("avancar_para_pagamento", self.balcao.avancar_para_pagamento),
                             ("enviar_para_autorizacao", self.balcao.enviar_para_autorizacao),
                             ("lancar", self.balcao.lancar),
                             ("conferir", self.balcao.conferir),
                             ("arquivar", self.balcao.arquivar)):
            if acao in acoes:
                if acao == "conferir" and any("Segregação de funções" in b for b in
                                              self.balcao.bloqueios(f"processo:{processo.pk}", acao)):
                    continue  # quem lançou ou pagou não confere: fica para o supervisor
                # Já tentou e a tela recusou: só tenta de novo quando o motivo sair (não repete o erro todo dia).
                if (processo.pk, acao) in self.recusados and self.balcao.bloqueios(f"processo:{processo.pk}", acao):
                    return None
                r = metodo(processo)
                if not r.ok:
                    self.recusados.add((processo.pk, acao))
                return r
        if "registrar_comprovante" in acoes:
            valor = self._valor_a_pagar(processo)
            pdf = pdf_do_documento("Comprovante de pagamento", {"favorecido": str(processo.credor),
                                   "valor": float(valor), "data": self.ctx.dia}, "SIM")
            r = self.balcao.registrar_comprovante(processo, pdf=pdf, valor_pago=valor,
                                                  data_pagamento=self.ctx.dia)
            erros = " ".join(r.resposta.erros) if r.resposta else ""
            if not r.ok and "Soma dos comprovantes" in erros and processo.pk not in self.valor_corrigido:
                return [r, *self._corrigir_valor(processo)]
            return r
        return None

    def _atender_recusa(self, processo, recusa) -> list[Resultado] | None:
        """O ordenador recusou: o setor pede ao credor o que a justificativa aponta, anexa e reenvia.

        A resposta vem do "mundo externo" do caso (``respostas_do_mundo``). Sem resposta com anexo,
        o processo fica parado aguardando providência (não volta à autorização do mesmo jeito).
        """
        caso_id = self.ctx.caso_do_processo.get(processo.pk, "")
        caso = self.ctx.acervo.casos.get(caso_id)
        ref = f"processo:{processo.pk}"
        self.ctx.achado("recusa_do_ordenador", recusa.justificativa, caso_id, ref, self.balcao.chave)
        achado = resposta_do_mundo(caso, recusa.justificativa)
        anexo = (achado[1].get("anexo") if achado else None) or None
        if anexo is None:
            self.aguardando_providencia.add(processo.pk)
            self.ctx.achado("aguardando_providencia", "O contas a pagar não tem como atender a recusa sozinho "
                            f"(nenhuma resposta do credor resolve: \"{recusa.justificativa}\")", caso_id, ref,
                            self.balcao.chave)
            return None
        contato, resposta = achado
        self.ctx.achado("contato_externo", f"Pediu a {contato} o que o ordenador apontou: "
                        f"\"{resposta.get('resposta', '')}\"", caso_id, ref, self.balcao.chave)
        tipo_doc = self._parametro("tipos_documento_por_modelo", padrao={}).get(anexo["modelo"])
        ra = self.balcao.anexar_documento(processo, tipo_doc, anexo["arquivo"],
                                          pdf_do_documento(anexo["modelo"], anexo.get("campos", {}), caso_id))
        ra.dados["caso"] = caso_id
        resultados = [ra]
        if ra.ok:
            resultados.append(self.balcao.enviar_para_autorizacao(processo))
        else:
            self.aguardando_providencia.add(processo.pk)
        return resultados

    def _corrigir_valor(self, processo) -> list[Resultado]:
        """O sistema recusou o comprovante pela soma: o setor desfaz o lançamento e corrige a cobrança.

        Pede ao credor o boleto pelo valor líquido (resposta do "mundo externo" no caso, se houver);
        sem resposta, paga o líquido por transferência. Nos dois casos o lançamento é refeito.
        """
        caso_id = self.ctx.caso_do_processo.get(processo.pk, "")
        caso = self.ctx.acervo.casos.get(caso_id)
        ref = f"processo:{processo.pk}"
        resultados = [self.balcao.desfazer_lancamento(processo)]
        if resultados[0].observacao:
            self.ctx.achado("ux", f"Desfazer lançamento: {resultados[0].observacao}", caso_id, ref, self.balcao.chave)
        boleto_novo = None
        for credor, respostas in ((caso.dados.get("respostas_do_mundo") or {}) if caso else {}).items():
            resposta = (respostas or {}).get("se_pedirem_boleto_corrigido")
            if resposta and (resposta.get("anexo") or {}).get("modelo") == "Boleto bancário":
                boleto_novo = resposta["anexo"]
                self.ctx.achado("contato_externo", f"Pediu a {credor} boleto pelo valor líquido: "
                                f"\"{resposta.get('resposta', '')}\"", caso_id, ref, self.balcao.chave)
                break
        if boleto_novo:
            tipo_doc = self._parametro("tipos_documento_por_modelo", padrao={}).get(boleto_novo["modelo"])
            ra = self.balcao.anexar_documento(processo, tipo_doc, boleto_novo["arquivo"],
                                              pdf_do_documento(boleto_novo["modelo"], boleto_novo.get("campos", {}),
                                                               caso_id))
            ra.dados["caso"] = caso_id
            resultados.append(ra)
            if not ra.ok:
                self.ctx.achado("bloqueio_indevido", "Boleto corrigido não pôde ser anexado ao processo já "
                                f"autorizado: {ra.resposta.resumo() if ra.resposta else ra.observacao}",
                                caso_id, ref, self.balcao.chave)
            self.valor_corrigido[processo.pk] = dinheiro(boleto_novo["campos"]["valor"])
        else:
            self.valor_corrigido[processo.pk] = processo.valor_liquido
        return resultados


def ultima_recusa_do_ordenador(processo):
    """Registro da recusa, se a última tramitação do processo foi uma recusa de autorização."""
    from django.contrib.contenttypes.models import ContentType

    from commons.workflow.models import TransicaoRegistro

    ultimo = TransicaoRegistro.objects.filter(
        content_type=ContentType.objects.get_for_model(processo), object_id=processo.pk,
    ).order_by("-criado_em", "-pk").first()
    return ultimo if ultimo is not None and ultimo.transicao == "recusar_autorizacao" else None


def ultima_recusa_da_contabilidade(processo):
    """Registro da recusa, se a última tramitação do processo foi a contabilidade devolvendo-o à conferência."""
    from django.contrib.contenttypes.models import ContentType

    from commons.workflow.models import TransicaoRegistro

    ultimo = TransicaoRegistro.objects.filter(
        content_type=ContentType.objects.get_for_model(processo), object_id=processo.pk,
    ).order_by("-criado_em", "-pk").first()
    return ultimo if ultimo is not None and ultimo.transicao == "recusar_contabilizacao" else None


class Fiscal(Politica):
    nome = "fiscal"

    def trabalhar(self) -> list[Resultado]:
        if self.ctx.ia and self.ctx.ia.ativo("fiscal"):
            from .agentes_setores import KitFiscal, trabalho_por_kit

            return trabalho_por_kit(self, KitFiscal)
        resultados = []
        for processo in Processo.objects.filter(estado="aguardando_liquidacao"):
            for nota in self.balcao.notas_a_atestar(processo):
                resultados.append(self.balcao.atestar_nota(nota))
        return resultados


class Ordenador(Politica):
    nome = "ordenador"

    def trabalhar(self) -> list[Resultado]:
        if self.ctx.ia and self.ctx.ia.ativo("ordenador"):
            from .agentes import trabalho_do_ordenador

            return trabalho_do_ordenador(self)
        return self.autorizar_diarias() + self._uma_acao_por_item(
            lambda processo, item: self.balcao.autorizar(processo) if "autorizar" in item.acoes else None)


class Conferente(Politica):
    """Supervisor de contas a pagar: confere o processo pago que a própria pessoa não lançou nem pagou
    (segregação de funções, quando a instalação a liga)."""

    nome = "conferente"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.recusas_vistas: dict[int, tuple[int, int]] = {}  # processo → (registro da recusa, nº de documentos)

    def _conferir(self, processo, item):
        if "conferir" not in item.acoes or self.balcao.bloqueios(f"processo:{processo.pk}", "conferir"):
            return None
        recusa = ultima_recusa_da_contabilidade(processo)
        if recusa is not None:
            # Devolvido pela contabilidade: reconferir sem nada novo no processo seria pingue-pongue.
            n_docs = processo.documentos.count()
            vista = self.recusas_vistas.get(processo.pk)
            if vista is None or vista[0] != recusa.pk:
                self.recusas_vistas[processo.pk] = (recusa.pk, n_docs)
                self.ctx.achado("aguardando_providencia",
                                f"processo:{processo.pk} voltou da contabilidade ({recusa.justificativa or 'sem motivo'}); "
                                "o conferente espera a providência antes de reconferir",
                                self.ctx.caso_do_processo.get(processo.pk, ""), agente=self.balcao.chave)
                return None
            if vista[1] == n_docs:
                return None
        return self.balcao.conferir(processo)

    def trabalhar(self) -> list[Resultado]:
        return self._uma_acao_por_item(self._conferir)


class Contador(RotinaReinfDoContador, Politica):
    nome = "contador"

    def trabalhar(self) -> list[Resultado]:
        if self.ctx.ia and self.ctx.ia.ativo("contador"):
            from .agentes_setores import KitContador, trabalho_por_kit

            return trabalho_por_kit(self, KitContador) + self.transmitir_reinf()
        return self._uma_acao_por_item(
            lambda processo, item: self.balcao.contabilizar(processo) if "contabilizar" in item.acoes else None
        ) + self.transmitir_reinf()


class OperadorRetencoes(TrabalhoDeRetencoes, Politica):
    """Agrupa as retenções do mês fechado, anexa a guia antes da autorização e o comprovante depois do
    pagamento, e gera o lote da EFD-Reinf."""

    nome = "operador_retencoes"

    def trabalhar(self) -> list[Resultado]:
        if self.ctx.ia and self.ctx.ia.ativo("operador_retencoes"):
            from .agentes_retencoes import KitOperadorRetencoes, trabalho_por_kit

            return trabalho_por_kit(self, KitOperadorRetencoes)
        return self.tratar_retencoes()


class Conselheiro(Politica):
    nome = "conselheiro"

    def trabalhar(self) -> list[Resultado]:
        if self.ctx.ia and self.ctx.ia.ativo("conselheiro"):
            from .agentes_setores import KitConselheiro, trabalho_por_kit

            return trabalho_por_kit(self, KitConselheiro)
        itens = [i for i in self.balcao.caixa_de_entrada() if "aprovar_conselho" in i.acoes]
        if not itens:
            return []
        reuniao = reuniao_aberta()
        if reuniao is None:
            conf = self.ctx.acervo.parametros.get("reuniao_conselho", {})
            numero = (ReuniaoConselho.objects.order_by("-numero").values_list("numero", flat=True).first()
                      or conf.get("numero", 1) - 1) + 1
            self.balcao.criar_reuniao(numero, conf.get("trimestre_referencia", "Trimestre"),
                                      conf.get("data_reuniao") or self.ctx.dia)
            reuniao = reuniao_aberta()
        if reuniao is None:
            self.ctx.achado("travamento", "Conselheiro não conseguiu criar reunião", agente=self.balcao.chave)
            return []
        return self.balcao.aprovar_conselho_em_reuniao([processo_da_ref(i.ref) for i in itens], reuniao)


class Proponente(Politica):
    """Autoriza as diárias em que é proponente. Não autoriza pagamentos."""

    nome = "proponente"

    def trabalhar(self) -> list[Resultado]:
        if self.ctx.ia and self.ctx.ia.ativo("proponente"):
            from .agentes import trabalho_do_proponente

            return trabalho_do_proponente(self)
        return self.autorizar_diarias()


POLITICAS = {p.nome: p for p in (Politica, ContasAPagar, Conferente, Fiscal, Ordenador, Contador, Conselheiro,
                                  Proponente, OperadorRetencoes)}


def politica_para(pessoa: dict) -> str:
    if pessoa.get("politica"):
        return pessoa["politica"]
    for grupo in pessoa.get("grupos", []):
        if grupo in POLITICA_POR_GRUPO:
            return POLITICA_POR_GRUPO[grupo]
    return "ociosa"
