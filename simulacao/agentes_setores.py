"""Agentes Claude dos setores do processo de pagamento (Fase 2): contas a pagar, fiscal de contrato,
contador e conselheiro fiscal.

Mesma regra de ``agentes.py``: cada ferramenta só faz o que a tela daquela pessoa oferece, pelas views
reais (``Balcao``). O contas a pagar com IA também cuida das verbas (cálculo do reembolso, revisão,
agrupamento), da análise da prestação de contas da diária e da revisão da prestação de contas do
suprimento de fundos. A concessão do suprimento continua determinística (vem pronta do protocolo).
"""

from __future__ import annotations

import datetime as dt
import json
import re
from dataclasses import replace
from decimal import Decimal, InvalidOperation

from django.db.models import Q

from apps.cadastros.models import Credor
from apps.pagamentos.domain_models import (
    FormasPagamento,
    Processo,
    ReuniaoConselho,
    TiposPagamento,
)
from apps.pagamentos.services.revisao_fluxo import obter_tipos_documento_para_processo
from apps.suprimentos.models import PrestacaoContasSuprimento
from apps.verbas_indenizatorias.constants import EstadoVerba
from apps.verbas_indenizatorias.models import (
    Diaria,
    PrestacaoContasDiaria,
    ReembolsoCombustivel,
)
from commons.workflow.api import get_workflow

from .agentes import (
    FerramentasDePrestacao,
    Kit,
    _rs,
    _sem_acento,
    _texto_pdf,
    memoria_de_leitura,
    texto_suprimento,
)
from .balcao import Resultado, processo_da_ref, ref_processo, reuniao_aberta
from .balcao_verbas import ref_de
from .carga import Caso, contatos_atendidos, responder_contato
from .documentos import pdf_do_documento
from .semente import codigo_imposto_para


def _decimal(valor) -> Decimal:
    try:
        return Decimal(str(valor).replace("R$", "").strip().replace(".", "").replace(",", ".")
                       if "," in str(valor) else str(valor).replace("R$", "").strip())
    except InvalidOperation as exc:
        raise ValueError(f"valor inválido: {valor}") from exc


def _data(valor: str) -> dt.date:
    return dt.date.fromisoformat(str(valor).strip()[:10])


def texto_reembolso(r: ReembolsoCombustivel) -> str:
    trechos = [f"- {t.origem} → {t.destino} em {t.data:%d/%m/%Y}" for t in r.trechos.order_by("ordem")]
    return "\n".join([
        f"reembolso:{r.pk} — {r.rotulo_estado}",
        f"Diária: {ref_de(r.diaria) if r.diaria_id else '—'}; beneficiário: {r.beneficiario}",
        "Trechos com veículo próprio:", *(trechos or ["- (nenhum)"]),
        (f"Distância informada: {r.distancia_km or '—'} km; preço do combustível: {r.preco_combustivel or '—'}; "
         f"valor: {_rs(r.valor_total)}"),
    ])


class _Recusas:
    """Recusa com pendência pelos painéis do contador e do conselho."""

    def _caixa(self, acao: str) -> list[Processo]:
        return [p for p in Processo.objects.exclude(estado__in=self.balcao._estados_finais()).order_by("pk")
                if acao in self.balcao.acoes_disponiveis(p)]


class FerramentasDeSuprimento:
    """Revisão da prestação de contas do suprimento (decisão de 08/12/2026: o sistema avisa nota em CPF e valor
    acima do limite; quem decide aprovar ou devolver é o analista)."""

    def prestacoes_suprimento_pendentes(self) -> list[PrestacaoContasSuprimento]:
        return [p for p in PrestacaoContasSuprimento.objects.filter(estado="enviada").order_by("pk")
                if "aprovar" in self.balcao.acoes_disponiveis(p)
                or "devolver_para_correcao" in self.balcao.acoes_disponiveis(p)]

    def pendencias_de_suprimento(self):
        # A chave muda a cada reenvio, para a nova versão valer outra análise.
        return [(f"{ref_de(p)}@{p.estado}#{p.submetido_em:%Y%m%d%H%M%S%f}",
                 f"{ref_de(p)}: prestação de contas do suprimento de {p.suprimento.suprido}")
                for p in self.prestacoes_suprimento_pendentes()]

    def ferramentas_de_suprimento(self):
        return [self.ver_prestacao_suprimento, self.ler_comprovante_despesa, self.glosar_despesa,
                self.aprovar_prestacao_suprimento, self.devolver_prestacao_suprimento]

    def ver_prestacao_suprimento(self, ref: str) -> str:
        """Mostra a prestação de contas do suprimento como a tela de revisão: despesas (com os avisos do sistema),
        saldo a recolher e a tramitação.

        Args:
            ref: prestacao_suprimento:<número>.
        """
        prestacao = self._objeto(ref)
        if not isinstance(prestacao, PrestacaoContasSuprimento):
            return f"{ref} não é uma prestação de suprimento."
        return texto_suprimento(prestacao.suprimento)

    def aprovar_prestacao_suprimento(self, ref: str) -> str:
        """Aprova a prestação e encerra o suprimento (todas as despesas lançadas ficam aceitas).

        Args:
            ref: prestacao_suprimento:<número>.
        """
        prestacao = self._objeto(ref)
        return self._acao(self._do_caso(self.balcao.aprovar_prestacao_suprimento(prestacao), prestacao))

    def glosar_despesa(self, ref: str, nota_fiscal: str, motivo: str) -> str:
        """Glosa uma despesa da prestação em revisão: ela não é aceita e o valor passa ao que o suprido recolhe.

        Args:
            ref: prestacao_suprimento:<número>.
            nota_fiscal: Nº da nota ou cupom, como aparece em ver_prestacao_suprimento.
            motivo: Por que a despesa não é aceita (o suprido e o processo veem este texto).
        """
        prestacao = self._objeto(ref)
        despesa = prestacao.suprimento.despesas.filter(nota_fiscal=str(nota_fiscal).strip()).first()
        if despesa is None:
            return f"Nenhuma despesa com a nota {nota_fiscal} nesta prestação."
        return self._acao(self._do_caso(self.balcao.glosar_despesa(prestacao, despesa, motivo), prestacao),
                          decide=False)

    def devolver_prestacao_suprimento(self, ref: str, motivo: str) -> str:
        """Devolve a prestação ao suprido para correção. Ele não altera as despesas enviadas: só acrescenta o
        comprovante de devolução complementar (quando glosas aumentaram o valor a recolher) ou um documento de
        correção, e reenvia.

        Args:
            ref: prestacao_suprimento:<número>.
            motivo: O que o suprido precisa acrescentar (valor a recolher, documento pedido).
        """
        prestacao = self._objeto(ref)
        return self._acao(self._do_caso(self.balcao.devolver_prestacao_suprimento(prestacao, motivo), prestacao))

    def ler_comprovante_despesa(self, ref: str, nota_fiscal: str) -> str:
        """Abre o PDF de uma despesa da prestação (o mesmo que a tela de revisão abre), para conferir em nome
        de quem a nota foi emitida, os itens e a data.

        Args:
            ref: prestacao_suprimento:<número>.
            nota_fiscal: Nº da nota ou cupom, como aparece em ver_prestacao_suprimento.
        """
        prestacao = self._objeto(ref)
        despesa = prestacao.suprimento.despesas.filter(nota_fiscal=str(nota_fiscal).strip()).first()
        if despesa is None:
            return f"Nenhuma despesa com a nota {nota_fiscal} nesta prestação."
        if not despesa.arquivo:
            return f"A despesa da nota {nota_fiscal} não tem arquivo anexado."
        despesa.arquivo.open("rb")
        try:
            return _texto_pdf(despesa.arquivo.read())
        finally:
            despesa.arquivo.close()

    def _do_caso(self, resultado, prestacao):
        resultado.dados["caso"] = self.ctx.caso_da_ref.get(ref_de(prestacao.suprimento), "")
        return resultado


# ============================================================== fiscal
class KitFiscal(Kit):
    papel = "fiscal"
    cabecalho = "Notas fiscais aguardando o seu ateste (liquidação):"

    def funcoes(self):
        return [self.ver_notas_a_atestar, *super().funcoes(), self.meu_acompanhamento, self.atestar_nota]

    def meu_acompanhamento(self, ref: str) -> str:
        """O que você mesmo acompanhou da execução (visitas, termo de recebimento, livro de ocorrências).

        Args:
            ref: processo:<número>.
        """
        caso = self.ctx.acervo.casos.get(self._caso(ref))
        registro = caso.dados.get("registro_do_fiscal") if caso else None
        if not registro:
            # Sem registro no acervo: o fiscal acompanhou e o serviço ou a entrega saiu como a nota descreve.
            return ("Seu acompanhamento: você conferiu a execução no período e o serviço ou o material saiu "
                    "como a nota descreve, sem ocorrências.")
        pdf = pdf_do_documento(registro["modelo"], registro.get("campos", {}), caso.id)
        return "Seu acompanhamento (" + registro["modelo"] + "):\n" + _texto_pdf(pdf)[:4000]

    def _notas(self):
        return [(p, n) for p in Processo.objects.filter(estado="aguardando_liquidacao").order_by("pk")
                for n in self.balcao.notas_a_atestar(p)]

    def refs_visiveis(self):
        return {f"processo:{p.pk}" for p, _ in self._notas()}

    def pendencias(self):
        return [(f"processo:{p.pk}@nf{n.pk}", f"processo:{p.pk}: NF {n.numero_nota_fiscal} de {n.nome_emitente}")
                for p, n in self._notas()]

    def ver_notas_a_atestar(self) -> str:
        """Lista as notas fiscais em que você é o fiscal designado e que aguardam ateste."""
        return "\n".join(f"- processo:{p.pk}: NF {n.numero_nota_fiscal} de {n.nome_emitente} — {_rs(n.valor_bruto)}"
                         for p, n in self._notas()) or "Nenhuma nota aguardando você."

    def atestar_nota(self, ref: str, numero_nota: str) -> str:
        """Atesta que o serviço ou o material da nota foi entregue conforme o contrato.

        Args:
            ref: processo:<número>.
            numero_nota: Número da nota fiscal, como em ver_notas_a_atestar.
        """
        processo = self._objeto(ref)
        # Aceita o número com a série, como detalhar mostra ("1532/A"): na tela do GeCap o fiscal clica
        # na nota, não digita o número (achado da rodada de 08/12).
        numero = str(numero_nota).strip().split("/")[0].strip()
        notas = self.balcao.notas_a_atestar(processo)
        nota = next((n for n in notas if n.numero_nota_fiscal == numero), None)
        if nota is None:
            aguardando = ", ".join(n.numero_nota_fiscal for n in notas) or "nenhuma"
            return f"A NF {numero_nota} não aguarda o seu ateste em {ref}. Notas aguardando: {aguardando}."
        return self._acao(self.balcao.atestar_nota(nota), ref)


# ============================================================= contador
class KitContador(_Recusas, Kit):
    papel = "contador"
    cabecalho = "Processos pagos aguardando contabilização:"

    def funcoes(self):
        return [self.ver_caixa_de_entrada, *super().funcoes(), self.contabilizar, self.recusar_contabilizacao]

    def refs_visiveis(self):
        return {f"processo:{p.pk}" for p in self._caixa("contabilizar")}

    def pendencias(self):
        return [(f"processo:{p.pk}@{p.estado}", f"processo:{p.pk}: {p.credor} — {_rs(p.valor_liquido)}")
                for p in self._caixa("contabilizar")]

    def ver_caixa_de_entrada(self) -> str:
        """Lista os processos pagos que aguardam a sua contabilização."""
        return "\n".join(m for _, m in self.pendencias()) or "Nada a contabilizar."

    def contabilizar(self, ref: str) -> str:
        """Contabiliza o processo (lançamentos e retenções conferidos).

        Args:
            ref: processo:<número>.
        """
        return self._acao(self.balcao.contabilizar(self._objeto(ref)))

    def recusar_contabilizacao(self, ref: str, justificativa: str) -> str:
        """Devolve o processo à conferência com uma pendência.

        Args:
            ref: processo:<número>.
            justificativa: O que está errado (vira a pendência do processo; até 200 caracteres, como na tela).
        """
        return self._acao(self.balcao.recusar_contabilizacao(self._objeto(ref), justificativa))


# =========================================================== conselheiro
class KitConselheiro(_Recusas, Kit):
    papel = "conselheiro"
    cabecalho = "Processos contabilizados aguardando o Conselho Fiscal:"

    def funcoes(self):
        return [self.ver_caixa_de_entrada, *super().funcoes(), self.pautar_no_conselho, self.aprovar_no_conselho,
                self.recusar_no_conselho]

    def refs_visiveis(self):
        return {f"processo:{p.pk}" for p in self._caixa("aprovar_conselho")}

    def pendencias(self):
        return [(f"processo:{p.pk}@{p.estado}", f"processo:{p.pk}: {p.credor} — {_rs(p.valor_liquido)}")
                for p in self._caixa("aprovar_conselho")]

    def ver_caixa_de_entrada(self) -> str:
        """Lista os processos que aguardam a análise do Conselho Fiscal."""
        return "\n".join(m for _, m in self.pendencias()) or "Nada para o Conselho."

    def _reuniao(self):
        reuniao = reuniao_aberta()
        if reuniao is None:
            conf = self.ctx.acervo.parametros.get("reuniao_conselho", {})
            numero = (ReuniaoConselho.objects.order_by("-numero").values_list("numero", flat=True).first()
                      or conf.get("numero", 1) - 1) + 1
            self.balcao.criar_reuniao(numero, conf.get("trimestre_referencia", "Trimestre"),
                                      conf.get("data_reuniao") or self.ctx.dia)
            reuniao = reuniao_aberta()
        return reuniao

    def pautar_no_conselho(self, refs: list[str]) -> str:
        """Só põe os processos na pauta da reunião aberta (cria a reunião se não houver), sem aprovar nem recusar.
        O Conselho só delibera (aprova ou recusa) processo que está na pauta.

        Args:
            refs: Lista de processo:<número> a pautar.
        """
        processos = [self._objeto(r) for r in refs]
        reuniao = self._reuniao()
        if reuniao is None:
            return "Não foi possível abrir uma reunião do Conselho."
        resultados = self.balcao.pautar_no_conselho(processos, reuniao)
        return "\n".join(self._acao(r, decide=False) for r in resultados)

    def aprovar_no_conselho(self, refs: list[str]) -> str:
        """Põe os processos na pauta da reunião aberta (se ainda não estiverem; cria a reunião se não houver)
        e aprova cada um.

        Args:
            refs: Lista de processo:<número> a aprovar.
        """
        processos = [self._objeto(r) for r in refs]
        reuniao = self._reuniao()
        if reuniao is None:
            return "Não foi possível abrir uma reunião do Conselho."
        return "\n".join(self._acao(r) for r in self.balcao.aprovar_conselho_em_reuniao(processos, reuniao))

    def recusar_no_conselho(self, ref: str, justificativa: str) -> str:
        """Recusa o processo no Conselho Fiscal, com pendência. O processo precisa estar na pauta
        (use pautar_no_conselho antes).

        Args:
            ref: processo:<número>.
            justificativa: Motivo da recusa (vira a pendência do processo; até 200 caracteres, como na tela).
        """
        return self._acao(self.balcao.recusar_conselho(self._objeto(ref), justificativa))


# ========================================================= contas a pagar
ETAPAS_SIMPLES = ("avancar_para_pagamento", "enviar_para_autorizacao", "lancar", "desfazer_lancamento",
                  "arquivar")
# Distribuição de tarefas do setor (não é regra do sistema): a conferência do processo pago fica com o
# supervisor de contas a pagar. Ver acervo/manual_do_setor.md.
ETAPAS_DE_OUTRO_SERVIDOR = ("conferir",)


class KitContasAPagar(FerramentasDeSuprimento, FerramentasDePrestacao, Kit):
    """O operador de contas a pagar: abre o processo a partir do que chega, toca a esteira, trata recusas,
    calcula, revisa e agrupa verbas e analisa a prestação de contas das diárias."""

    papel = "contas_a_pagar"
    cabecalho = "Sua fila de hoje:"

    def funcoes(self):
        return [self.ver_caixa_postal, self.ler_documento_recebido, self.ver_caixa_de_entrada, *Kit.funcoes(self),
                self.opcoes_de_cadastro, self.cadastrar_processo, self.anexar_documento_recebido, self.remover_documento,
                self.registrar_nota_fiscal, self.atestar_nota_sem_fiscal, self.empenhar, self.executar_etapa,
                self.registrar_comprovante, self.corrigir_capa, self.cancelar_processo, self.revogar_autorizacao, self.descartar_expediente,
                self.cancelar_reembolso, self.consultar_distancia,
                self.consultar_preco_gasolina, self.informar_calculo_reembolso, self.revisar_verba,
                self.agrupar_verba, *self.ferramentas_de_prestacao(), *self.ferramentas_de_suprimento(),
                self.contatar]

    # -------------------------------------------------------------- apoio
    def _recebidos(self) -> list[Caso]:
        return [c for c in self.pol.casos_recebidos
                if c.id not in self.ctx.processos_do_caso and c.id not in self.ctx.expedientes_descartados]

    def _casos(self) -> list[Caso]:
        ids = {*(c.id for c in self.pol.casos_recebidos), *self.ctx.processos_do_caso}
        return [self.ctx.acervo.casos[i] for i in ids if i in self.ctx.acervo.casos]

    def _arquivos(self) -> dict[str, tuple[str, dict, Caso]]:
        docs = {}
        for caso in self._casos():
            for d in caso.documentos:
                docs[d.arquivo] = (d.modelo, d.campos, caso)
        for arquivo, (d, caso) in self.pol.recebidos.items():
            docs[arquivo] = (d["modelo"], d.get("campos", {}), caso)
        return docs

    def _pdf(self, arquivo: str):
        docs = self._arquivos()
        if arquivo not in docs:
            raise FileNotFoundError(f"Arquivo {arquivo} não está com você. Arquivos: {', '.join(docs) or 'nenhum'}")
        modelo, campos, caso = docs[arquivo]
        return pdf_do_documento(modelo, campos, caso.id), caso

    def _itens_com_bloqueios(self):
        saida = []
        for item in self.balcao.caixa_de_entrada():
            minhas = [a for a in item.acoes if a not in ETAPAS_DE_OUTRO_SERVIDOR]
            if item.acoes and not minhas:
                continue  # só resta etapa que o setor distribui a outra pessoa (conferir)
            item = replace(item, acoes=minhas)
            bloqueadas = {a: self.balcao.bloqueios(item.ref, a) for a in item.acoes}
            saida.append((item, [a for a, b in bloqueadas.items() if not b], {a: b for a, b in bloqueadas.items() if b}))
        return saida

    def _verbas(self):
        calcular = [r for r in ReembolsoCombustivel.objects.filter(
            estado__in=[EstadoVerba.SOLICITADA, EstadoVerba.APROVADA], diaria__isnull=False) if not r.calculo_informado]
        revisar = [v for m in (Diaria, ReembolsoCombustivel) for v in m.objects.filter(estado=EstadoVerba.APROVADA)
                   if "revisar" in self.balcao.acoes_disponiveis(v)]
        agrupar = [v for m in (Diaria, ReembolsoCombustivel)
                   for v in m.objects.filter(estado=EstadoVerba.REVISADA, processo__isnull=True)]
        return calcular, revisar, agrupar

    def refs_visiveis(self):
        refs = {f"processo:{pk}" for pk in Processo.objects.values_list("pk", flat=True)}
        refs |= {f"diaria:{pk}" for pk in Diaria.objects.values_list("pk", flat=True)}
        refs |= {f"reembolso:{pk}" for pk in ReembolsoCombustivel.objects.values_list("pk", flat=True)}
        refs |= {f"prestacao:{pk}" for pk in PrestacaoContasDiaria.objects.values_list("pk", flat=True)}
        refs |= {f"prestacao_suprimento:{pk}" for pk in PrestacaoContasSuprimento.objects.values_list("pk", flat=True)}
        return refs

    def pendencias(self):
        itens = [(f"expediente:{c.id}@novo", (f"expediente:{c.id} chegou ({c.chegada.get('canal', '')}): "
                                               f"{(c.chegada.get('mensagem') or c.titulo)[:160]}"))
                 for c in self._recebidos()]
        for item, livres, bloqueadas in self._itens_com_bloqueios():
            if not livres and bloqueadas and all(
                    any("Segregação de funções" in m for m in b) for b in bloqueadas.values()):
                continue  # só resta etapa que outra pessoa precisa fazer (ex.: conferir o que você pagou)
            # A chave muda quando muda o que bloqueia (ex.: o fiscal atestou): aí o item volta a valer conversa.
            assinatura = abs(hash(tuple(sorted((a, tuple(b)) for a, b in bloqueadas.items())))) % 10**6
            acoes = ", ".join(item.acoes) or item.motivo
            itens.append((f"{item.ref}@{item.estado}#{assinatura}",
                          f"{item.ref}: {item.titulo} — {item.rotulo_estado} ({acoes})"))
        calcular, revisar, agrupar = self._verbas()
        itens += [(f"{ref_de(r)}@calculo", f"{ref_de(r)}: informar km e preço do combustível") for r in calcular]
        itens += [(f"{ref_de(v)}@{v.estado}", f"{ref_de(v)}: revisar a verba aprovada") for v in revisar]
        itens += [(f"{ref_de(v)}@agrupar", f"{ref_de(v)}: agrupar em processo de pagamento") for v in agrupar]
        return itens + self.pendencias_de_prestacao() + self.pendencias_de_suprimento()

    def depois_da_conversa(self, chaves):
        for c in chaves:
            if c.startswith("expediente:") and c.split("@")[0].split(":")[1] in self.ctx.processos_do_caso:
                self.decididos.add(c.split("@")[0])

    def detalhar(self, ref: str) -> str:
        """Mostra os dados de um item: valores, documentos anexados (com o número de cada um) e a tramitação.

        Args:
            ref: processo:<n>, diaria:<n>, reembolso:<n> ou prestacao:<n>.
        """
        obj = self._objeto(ref)
        if isinstance(obj, ReembolsoCombustivel):
            return texto_reembolso(obj)
        return super().detalhar(ref)

    def novidades_fora_do_sistema(self) -> str:
        return "\n".join([super().novidades_fora_do_sistema(), self.ver_caixa_postal()])

    # -------------------------------------------------------- ferramentas
    def ver_caixa_postal(self) -> str:
        """Lista os expedientes que chegaram (e-mail, protocolo, sistema) e ainda não viraram processo, com os
        arquivos de cada um."""
        linhas = []
        for c in self._recebidos():
            linhas.append(f"expediente:{c.id} — {c.data_chegada:%d/%m/%Y}, {c.chegada.get('canal', '')}, de "
                          f"{c.chegada.get('de', '—')}: {c.chegada.get('mensagem', '')}")
            linhas += [f"   arquivo {d.arquivo} ({d.modelo})" for d in c.documentos]
        for msg in self.pol.mensagens_recebidas:
            linhas.append(f"[resposta recebida] {msg}")
        return "\n".join(linhas) or "Nada novo na caixa postal."

    def ler_documento_recebido(self, arquivo: str, completo: bool = False) -> str:
        """Lê o texto de um arquivo recebido (antes de anexar ao processo). Arquivo já lido volta só com o
        início; peça completo=true para o texto inteiro.

        Args:
            arquivo: Nome do arquivo, como em ver_caixa_postal.
            completo: true para receber o texto inteiro mesmo que você já o tenha lido.
        """
        texto = _texto_pdf(self._pdf(arquivo)[0])[:6000]
        return memoria_de_leitura(self.pol, f"recebido:{arquivo.strip()}", texto, self.ctx.dia, completo)

    def ver_caixa_de_entrada(self) -> str:
        """Lista o que está com você no sistema: processos com ação pendente (e o que bloqueia cada ação), verbas a
        calcular, revisar ou agrupar e prestações de contas a analisar."""
        linhas = [m for c, m in self.pendencias() if not c.startswith(("expediente:", "processo:"))]
        for item, livres, bloqueadas in self._itens_com_bloqueios():
            partes = [f"{item.ref}: {item.titulo} — {item.rotulo_estado}"]
            if livres:
                partes.append(f"ações: {', '.join(livres)}")
            if item.motivo:
                partes.append(item.motivo)
            partes += [f"{a} bloqueada: {'; '.join(b)}" for a, b in bloqueadas.items()]
            linhas.append(" | ".join(partes))
        return "\n".join(linhas) or "Fila vazia."

    def opcoes_de_cadastro(self, tipo_pagamento: str = "") -> str:
        """Mostra as listas dos formulários: credores (nome e CPF/CNPJ), tipos e formas de pagamento, fiscais,
        códigos de retenção e, se informado o tipo de pagamento, os tipos de documento aceitos.

        Args:
            tipo_pagamento: Opcional; para listar os tipos de documento aceitos nesse tipo de pagamento.
        """
        from django.contrib.auth.models import User

        dados = {
            "credores": [f"{c.nome} ({c.cpf_cnpj})" for c in Credor.objects.filter(ativo=True).order_by("nome")[:80]],
            "tipos_de_pagamento": list(TiposPagamento.objects.values_list("tipo_pagamento", flat=True)),
            "formas_de_pagamento": list(FormasPagamento.objects.values_list("forma_pagamento", flat=True)),
            "fiscais": [u.get_full_name() or u.username for u in User.objects.filter(
                Q(groups__name="FISCAL DE CONTRATO")).distinct()],
            "retencoes": sorted({d.get("chave_na_nota", "") for d, _ in self.ctx.mundo.codigos_imposto}),
        }
        if tipo_pagamento:
            processo = Processo(tipo_pagamento=TiposPagamento.objects.filter(
                tipo_pagamento__iexact=tipo_pagamento).first())
            dados["tipos_de_documento"] = list(obter_tipos_documento_para_processo(processo)
                                               .values_list("tipo_documento", flat=True))
        return json.dumps(dados, ensure_ascii=False, indent=1)

    def cadastrar_processo(self, expediente: str, credor: str, tipo_pagamento: str, forma_pagamento: str,
                           data_vencimento: str, detalhamento: str) -> str:
        """Abre o processo de pagamento de um expediente (já com a marcação "a empenhar").

        Args:
            expediente: expediente:<id>, como na caixa postal.
            credor: CPF/CNPJ ou nome do credor, como no cadastro.
            tipo_pagamento: Como na lista de tipos de pagamento.
            forma_pagamento: Como na lista de formas de pagamento.
            data_vencimento: AAAA-MM-DD, como no boleto ou na fatura. Vazio se o documento não traz
                vencimento: o sistema aplica o prazo padrão da instalação, se houver, ou recusa.
            detalhamento: Resumo do objeto do pagamento.
        """
        caso = self.ctx.acervo.casos.get(expediente.split(":")[-1].strip())
        if caso is None or caso not in self.pol.casos_recebidos:
            return f"{expediente} não está na sua caixa postal."
        doc = re.sub(r"\D", "", credor)
        cred = (Credor.objects.filter(cpf_cnpj=doc).first() if len(doc) >= 11 else None) or next(
            (c for c in Credor.objects.filter(ativo=True) if _sem_acento(c.nome) == _sem_acento(credor).strip()), None)
        tipo = TiposPagamento.objects.filter(tipo_pagamento__iexact=tipo_pagamento.strip()).first()
        forma = FormasPagamento.objects.filter(forma_pagamento__iexact=forma_pagamento.strip()).first()
        faltando = [n for n, v in (("credor", cred), ("tipo de pagamento", tipo), ("forma de pagamento", forma)) if not v]
        if faltando:
            return f"Não achei na lista: {', '.join(faltando)}. Consulte opcoes_de_cadastro."
        r = self.balcao.criar_processo(credor=cred, tipo_pagamento=tipo, forma_pagamento=forma,
                                       data_vencimento=_data(data_vencimento) if str(data_vencimento or "").strip() else None,
                                       detalhamento=detalhamento)
        r.dados["caso"] = caso.id
        if r.ok and r.ref:
            self.ctx.vincular(caso, processo_da_ref(r.ref))
        return self._acao(r)

    def anexar_documento_recebido(self, ref: str, arquivo: str, tipo_documento: str) -> str:
        """Anexa ao processo um arquivo recebido.

        Args:
            ref: processo:<número>.
            arquivo: Nome do arquivo recebido.
            tipo_documento: Tipo de documento aceito no tipo de pagamento do processo.
        """
        processo = self._objeto(ref)
        conteudo, _ = self._pdf(arquivo)
        r = self.balcao.anexar_documento(processo, tipo_documento, arquivo, conteudo)
        texto = self._acao(r, ref, decide=False)
        if r.ok:
            doc = processo.documentos.order_by("-pk").first()
            texto += f" | anexado como documento {doc.pk}"
        return texto

    def remover_documento(self, ref: str, documento: int, motivo: str) -> str:
        """Exclui do processo um documento anexado por engano ou substituído (ex.: boleto trocado por outro).

        Args:
            ref: processo:<número>.
            documento: Número do documento (ver detalhar).
            motivo: Por que o documento sai (fica registrado como observação).
        """
        processo = self._objeto(ref)
        if not processo.documentos.filter(pk=int(documento)).exists():
            return f"{ref} não tem o documento {documento}."
        texto = self._acao(self.balcao.remover_documento(processo, int(documento)), ref, decide=False)
        self.ctx.achado("observacao_agente", f"[baixa] documento {documento} removido: {motivo}", self._caso(ref), ref,
                        self.balcao.chave)
        return texto

    def registrar_nota_fiscal(self, ref: str, documento: int, numero: str, data_emissao: str, valor_bruto: str,
                              serie: str = "", fiscal: str = "", municipio_prestacao: str = "",
                              retencoes: list[dict] | None = None) -> str:
        """Marca um documento anexado como nota fiscal e preenche a gestão fiscal (emitente = credor do processo).

        Args:
            ref: processo:<número>.
            documento: Número do documento anexado que é a nota (ver detalhar).
            numero: Número da nota.
            data_emissao: AAAA-MM-DD.
            valor_bruto: Valor dos serviços/produtos.
            serie: Série, se houver.
            fiscal: Nome do fiscal de contrato que vai atestar (vazio se não houver fiscal).
            municipio_prestacao: Município onde o serviço foi prestado (define o código do ISS).
            retencoes: Retenções destacadas na nota: [{"imposto": "ISS", "base": "1000.00", "valor": "50.00"}].
        """
        from django.contrib.auth.models import User

        processo = self._objeto(ref)
        doc = processo.documentos.filter(pk=int(documento)).first()
        if doc is None:
            return f"O documento {documento} não está anexado a {ref}."
        fiscal_user = None
        if fiscal.strip():
            fiscal_user = next((u for u in User.objects.filter(groups__name="FISCAL DE CONTRATO").distinct()
                                if _sem_acento(fiscal) in {_sem_acento(u.get_full_name()), _sem_acento(u.username)}),
                               None)
            if fiscal_user is None:
                return f"Fiscal '{fiscal}' não está na lista de fiscais."
        bruto = _decimal(valor_bruto)
        lista = []
        for item in retencoes or []:
            codigo = codigo_imposto_para(self.ctx.mundo, item.get("imposto", ""), municipio_prestacao or None)
            if codigo is None:
                return (f"Retenção '{item.get('imposto')}' sem código cadastrado"
                        f"{' para ' + municipio_prestacao if municipio_prestacao else ''}. Consulte opcoes_de_cadastro.")
            lista.append((codigo, _decimal(item.get("base") or bruto), _decimal(item.get("valor"))))
        r = self.balcao.registrar_nota_fiscal(processo, doc, emitente=processo.credor, numero=str(numero),
                                              serie=str(serie), data_emissao=_data(data_emissao), valor_bruto=bruto,
                                              fiscal=fiscal_user, retencoes=lista)
        return self._acao(r, ref, decide=False)

    def atestar_nota_sem_fiscal(self, ref: str, numero_nota: str) -> str:
        """Atesta uma nota que não tem fiscal designado (o backoffice atesta pela tela de liquidação).

        Args:
            ref: processo:<número>.
            numero_nota: Número da nota fiscal.
        """
        processo = self._objeto(ref)
        numero = str(numero_nota).strip().split("/")[0].strip()  # aceita "1532/A", como detalhar mostra
        # O backoffice atesta pela tela de liquidação as notas sem fiscal designado. Antes a ferramenta
        # procurava as notas em que o próprio operador era o fiscal e recusava toda nota sem fiscal
        # (achado da rodada C02-C16 de 08/12).
        nota = processo.notas_fiscais.filter(numero_nota_fiscal=numero).first()
        if nota is None:
            return f"{ref} não tem a NF {numero_nota}. Notas do processo: " + (
                ", ".join(processo.notas_fiscais.values_list("numero_nota_fiscal", flat=True)) or "nenhuma") + "."
        if nota.atestada:
            return f"A NF {numero_nota} de {ref} já está atestada."
        fiscal = getattr(getattr(nota, "liquidacao", None), "fiscal_contrato", None)
        if fiscal is not None and fiscal.pk != self.balcao.usuario.pk:
            return (f"A NF {numero_nota} de {ref} tem fiscal designado ({fiscal.get_full_name() or fiscal.username}): "
                    "quem atesta é o fiscal.")
        if processo.estado != "aguardando_liquidacao":
            return f"{ref} não está em AGUARDANDO LIQUIDAÇÃO: o ateste é feito nessa etapa."
        return self._acao(self.balcao.atestar_nota(nota), ref)

    def empenhar(self, ref: str) -> str:
        """Registra o empenho do processo. A ferramenta emite a nota de empenho no SISCAC e anexa o PDF
        (documento orçamentário) sozinha: não espere esse arquivo na caixa postal.

        Args:
            ref: processo:<número>.
        """
        processo = self._objeto(ref)
        numero = f"{self.ctx.dia.year}NE{processo.pk:06d}"
        caso = self.ctx.acervo.casos.get(self._caso(ref))
        data = caso.data_do_empenho(self.ctx.dia) if caso else self.ctx.dia
        pdf = pdf_do_documento("Nota de empenho (SISCAC)", {"numero": numero, "credor": str(processo.credor),
                               "data": data}, "SIM")
        return self._acao(self.balcao.empenhar(processo, numero=numero, data=data, ano=data.year, pdf=pdf))

    def executar_etapa(self, ref: str, etapa: str) -> str:
        """Executa uma etapa simples da esteira do processo.

        Args:
            ref: processo:<número>.
            etapa: avancar_para_pagamento, enviar_para_autorizacao, lancar, desfazer_lancamento ou arquivar.
        """
        if etapa in ETAPAS_DE_OUTRO_SERVIDOR:
            return "No setor, a conferência do processo pago é feita pelo supervisor de contas a pagar."
        if etapa not in ETAPAS_SIMPLES:
            return f"Etapa desconhecida: {etapa}. Use uma de: {', '.join(ETAPAS_SIMPLES)}."
        processo = self._objeto(ref)
        # Como na tela: o botão só aparece quando a etapa está disponível para você no estado atual.
        disponiveis = [t.acao for t in get_workflow(processo).transicoes_disponiveis(processo, self.balcao.usuario)]
        if etapa not in disponiveis:
            motivos = self.balcao.bloqueios(ref_processo(processo), etapa)
            return (f"O sistema não oferece '{etapa}' para {ref_processo(processo)} agora "
                    f"(estado: {processo.rotulo_estado}). Etapas disponíveis para você: "
                    f"{', '.join(disponiveis) or 'nenhuma'}."
                    + (f" Motivos informados pelo sistema: {'; '.join(motivos)}" if motivos else ""))
        return self._acao(getattr(self.balcao, etapa)(processo))

    def registrar_comprovante(self, ref: str, valor_pago: str) -> str:
        """Registra o comprovante bancário do pagamento feito hoje. A ferramenta baixa o PDF do internet
        banking e o anexa sozinha: não espere esse arquivo na caixa postal.

        Args:
            ref: processo:<número>.
            valor_pago: Valor efetivamente pago.
        """
        processo = self._objeto(ref)
        valor = _decimal(valor_pago)
        pdf = pdf_do_documento("Comprovante de pagamento", {"favorecido": str(processo.credor), "valor": float(valor),
                               "data": self.ctx.dia}, "SIM")
        return self._acao(self.balcao.registrar_comprovante(processo, pdf=pdf, valor_pago=valor,
                                                            data_pagamento=self.ctx.dia))

    def corrigir_capa(self, ref: str, tipo_pagamento: str = "", forma_pagamento: str = "") -> str:
        """Corrige a capa do processo (tela "Editar capa"): tipo e/ou forma de pagamento.

        Args:
            ref: processo:<número>.
            tipo_pagamento: Novo tipo, como na lista de tipos (vazio = não muda).
            forma_pagamento: Nova forma, como na lista de formas (vazio = não muda).
        """
        tipo = forma = None
        if tipo_pagamento.strip():
            tipo = TiposPagamento.objects.filter(tipo_pagamento__iexact=tipo_pagamento.strip()).first()
            if tipo is None:
                return f"Tipo de pagamento desconhecido: {tipo_pagamento}. Veja opcoes_de_cadastro."
        if forma_pagamento.strip():
            forma = FormasPagamento.objects.filter(forma_pagamento__iexact=forma_pagamento.strip()).first()
            if forma is None:
                return f"Forma de pagamento desconhecida: {forma_pagamento}. Veja opcoes_de_cadastro."
        if tipo is None and forma is None:
            return "Nada a corrigir: informe o tipo ou a forma de pagamento."
        return self._acao(self.balcao.corrigir_capa(self._objeto(ref), tipo_pagamento=tipo, forma_pagamento=forma))

    def descartar_expediente(self, expediente: str, motivo: str) -> str:
        """Arquiva um expediente da caixa postal sem abrir processo (ex.: reenvio de nota já paga).

        Args:
            expediente: expediente:<caso>, como em ver_caixa_postal.
            motivo: Por que não vira processo (ex.: "reenvio da NF 640, já paga no processo:9").
        """
        caso_id = expediente.split(":", 1)[-1].strip()
        if caso_id not in {c.id for c in self._recebidos()}:
            return f"{expediente} não está na sua caixa postal."
        self.ctx.expedientes_descartados[caso_id] = motivo
        self.ctx.achado("expediente_descartado", f"{self.balcao.chave} arquivou {expediente} sem processo: {motivo}",
                        caso_id, agente=self.balcao.chave)
        return f"{expediente} arquivado sem processo."

    def cancelar_processo(self, ref: str, justificativa: str) -> str:
        """Cancela o processo.

        Args:
            ref: processo:<número>.
            justificativa: Motivo do cancelamento.
        """
        return self._acao(self.balcao.cancelar(self._objeto(ref), justificativa))

    def revogar_autorizacao(self, ref: str, justificativa: str) -> str:
        """Retira da fila de pagamento um processo já autorizado; ele volta para nova autorização.

        Autorizar não obriga a pagar: use quando algo mudou depois da autorização (ex.: destino do
        pagamento, valor) e o ordenador precisa autorizar de novo.

        Args:
            ref: processo:<número>.
            justificativa: Motivo da revogação.
        """
        return self._acao(self.balcao.revogar_autorizacao(self._objeto(ref), justificativa))

    def cancelar_reembolso(self, ref: str, justificativa: str) -> str:
        """Cancela um reembolso de combustível que não é devido (ex.: regra da instalação nega).

        Args:
            ref: reembolso:<número>.
            justificativa: Motivo do cancelamento.
        """
        return self._acao(self.balcao.cancelar_reembolso(self._objeto(ref), justificativa))

    def consultar_distancia(self, origem: str, destino: str) -> str:
        """Consulta a distância rodoviária entre duas cidades no serviço de mapas (só ida).

        Args:
            origem: Cidade de origem.
            destino: Cidade de destino.
        """
        distancias = self.ctx.acervo.parametros.get("distancias_rodoviarias_km", {}) or {}
        alvo = {_sem_acento(origem).strip(), _sem_acento(destino).strip()}
        chave = next((k for k in distancias if {_sem_acento(x) for x in k.split("-")} == alvo), None)
        limitrofes = self.ctx.acervo.parametros.get("municipios_limitrofes", {}) or {}
        vizinhos = any(_sem_acento(b).strip() in {_sem_acento(x) for x in (limitrofes.get(a) or [])}
                       for a, b in ((origem.strip(), destino), (destino.strip(), origem)))
        aviso = " Os dois municípios são limítrofes (mesma região metropolitana)." if vizinhos else ""
        return (f"{distancias[chave]} km (ida).{aviso}" if chave else "O mapa não encontrou essa rota.")

    def consultar_preco_gasolina(self, mes: str) -> str:
        """Consulta o preço médio da gasolina no estado no mês (levantamento oficial de preços).

        Args:
            mes: AAAA-MM.
        """
        precos = (self.ctx.acervo.parametros.get("combustivel", {}) or {}).get("preco_medio_gasolina_sc") or {}
        preco = precos.get(mes.strip())
        return f"R$ {preco} por litro" if preco is not None else f"Sem preço publicado para {mes}."

    def informar_calculo_reembolso(self, ref: str, distancia_km: str, preco_litro: str,
                                   destino_nao_limitrofe: bool = True) -> str:
        """Informa a distância total (ida e volta) e o preço do combustível do reembolso.

        Args:
            ref: reembolso:<número>.
            distancia_km: Distância total percorrida, em km.
            preco_litro: Preço médio da gasolina no período.
            destino_nao_limitrofe: Confirme que o destino não é município limítrofe nem da mesma região metropolitana.
        """
        r = self._objeto(ref)
        return self._acao(self.balcao.informar_calculo_reembolso(
            r, preco=_decimal(preco_litro), km=_decimal(distancia_km), nao_limitrofe=destino_nao_limitrofe), ref)

    def revisar_verba(self, ref: str) -> str:
        """Revisa uma verba aprovada (diária ou reembolso), liberando-a para pagamento.

        Args:
            ref: diaria:<número> ou reembolso:<número>.
        """
        verba = self._objeto(ref)
        return self._acao(self.balcao.revisar_verba("diaria" if isinstance(verba, Diaria) else "reembolso", verba))

    def agrupar_verba(self, ref: str) -> str:
        """Agrupa uma verba revisada em um processo de pagamento.

        Args:
            ref: diaria:<número> ou reembolso:<número>.
        """
        verba = self._objeto(ref)
        r = self.balcao.agrupar_verba("diaria" if isinstance(verba, Diaria) else "reembolso", verba)
        verba.refresh_from_db()
        if verba.processo_id:
            r.ok = True  # reembolso vai ao processo sem mudar de estado
            caso = self.ctx.acervo.casos.get(self.ctx.caso_da_ref.get(ref, ""))
            if caso and verba.processo_id not in self.ctx.processos_do_caso.get(caso.id, []):
                self.ctx.vincular(caso, verba.processo)
        return self._acao(r, ref)

    def contatar(self, quem: str, assunto: str) -> str:
        """Fala com alguém de fora do sistema (credor, fiscal, distribuidora) por e-mail ou telefone.

        Args:
            quem: Com quem você fala.
            assunto: O que você pede.
        """
        respostas = responder_contato(self._casos(), quem, assunto, contatos_atendidos(self.pol))
        if respostas:
            textos = []
            for caso, contato, _gatilho, resposta in respostas:
                texto = f"{contato}: {resposta.get('resposta', '')}"
                anexo = resposta.get("anexo")
                if anexo:
                    self.pol.recebidos[anexo["arquivo"]] = (anexo, caso)
                    texto += (f" (arquivo recebido: {anexo['arquivo']}; para juntá-lo ao processo use "
                              f"anexar_documento_recebido com arquivo={anexo['arquivo']})")
                self.pol.mensagens_recebidas.append(texto)
                textos.append(texto)
            texto = " | ".join(textos)
            self.ctx.achado("contato_externo", f"{self.balcao.chave} pediu a {quem}: {assunto} → {texto}", caso.id,
                            agente=self.balcao.chave)
            return texto
        return f"{quem} não respondeu ao pedido."


def trabalho_por_kit(politica, kit_cls) -> list[Resultado]:
    from .agentes import executar

    return executar(politica, kit_cls(politica))

