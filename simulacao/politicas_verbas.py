"""Políticas determinísticas das verbas (diária, reembolso de combustível, prestação de contas).

Ingênuas como as do processo: seguem o pedido como veio, sem procurar defeitos. A exceção é o
contas a pagar no reembolso, que informa os km pela distância do mapa (o acervo dá a distância
rodoviária entre as cidades), como manda a regra, e não pelo que o beneficiário declarou.
"""

from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal

from apps.verbas_indenizatorias.constants import EstadoVerba
from apps.verbas_indenizatorias.models import (
    Diaria,
    PrestacaoContasDiaria,
    ReembolsoCombustivel,
)

from .balcao_verbas import ref_de
from .carga import Caso, resposta_do_mundo
from .documentos import pdf_do_documento
from .politicas_suprimento import RotinasDoSuprido


def ultima_devolucao(prestacao):
    """Registro da devolução para correção, se foi a última tramitação da prestação."""
    from django.contrib.contenttypes.models import ContentType

    from commons.workflow.models import TransicaoRegistro

    ultimo = TransicaoRegistro.objects.filter(
        content_type=ContentType.objects.get_for_model(prestacao), object_id=prestacao.pk,
    ).order_by("-criado_em", "-pk").first()
    return ultimo if ultimo is not None and ultimo.transicao == "devolver_para_correcao" else None


class RotinasDeServidor(RotinasDoSuprido):
    """O que qualquer funcionário faz por si: pedir diária e prestar contas da própria diária."""

    def rotinas_pessoais(self) -> list:
        if self.ctx.ia and self.ctx.ia.ativo("beneficiario"):
            from .agentes import trabalho_do_beneficiario

            novos = [c for c in self.caixa_postal if c.fluxo == "verbas"]
            self.caixa_postal[:] = [c for c in self.caixa_postal if c.fluxo != "verbas"]
            return trabalho_do_beneficiario(self, novos) + self.rotinas_do_suprido()
        # Teto de IA atingido: os pedidos que o agente recebeu e não cadastrou voltam para a política.
        pendentes = [c for c in self.casos_de_verbas if c.id not in self.ctx.refs_do_caso]
        self.casos_de_verbas.clear()
        self.caixa_postal[:0] = pendentes
        resultados = []
        restantes = []
        for caso in self.caixa_postal:
            if caso.fluxo == "verbas":
                resultados.extend(self._pedir_diaria(caso))
            else:
                restantes.append(caso)
        self.caixa_postal[:] = restantes
        resultados.extend(self._prestar_contas())
        resultados.extend(self.rotinas_do_suprido())
        return resultados

    def _parametro_verbas(self, *chaves, padrao=None):
        valor = self.ctx.acervo.parametros.get("diarias", {})
        for chave in chaves:
            valor = (valor or {}).get(chave)
        return valor if valor is not None else padrao

    def _pedir_diaria(self, caso: Caso) -> list:
        pedido = caso.dados.get("pedido", {})
        trechos = pedido.get("trechos") or []
        credor = self.ctx.mundo.credores.get(caso.dados.get("beneficiario"))
        proponente = self.ctx.mundo.usuarios.get(pedido.get("proponente"))
        if credor is None or not trechos:
            self.ctx.achado("dado_ausente", "Beneficiário sem cadastro de credor ou pedido sem trechos", caso.id,
                            agente=self.balcao.chave)
            return []
        meios = self.ctx.mundo.meios_de_transporte
        meio = meios.get(trechos[0].get("meio"))
        if meio is None:
            self.ctx.achado("dado_ausente", f"Meio de transporte '{trechos[0].get('meio')}' sem cadastro", caso.id,
                            agente=self.balcao.chave)
        origem = trechos[0]["origem"]
        destinos = list(dict.fromkeys(t["destino"] for t in trechos if t["destino"] != origem))
        fora = any(d in (self._parametro_verbas("cidades_fora_da_jurisdicao", padrao=[]) or []) for d in destinos)
        def cadastrar(proponente):
            r = self.balcao.cadastrar_diaria(
                beneficiario=credor, proponente=proponente, data_solicitacao=self.ctx.dia,
                saida=trechos[0]["data"], retorno=trechos[-1]["data"], origem=origem, destino=", ".join(destinos),
                objetivo=pedido.get("motivo", caso.titulo), meio=meio, fora_da_jurisdicao=fora)
            r.dados["caso"] = caso.id
            return r

        r = cadastrar(proponente)
        resultados = [r]
        recusa = r.resposta.resumo() if r.resposta and not r.ok else ""
        substituto = self.ctx.mundo.usuarios.get(self._parametro_verbas("proponente_substituto") or "")
        if "campo Proponente" in recusa and substituto is not None and substituto != proponente:
            self.ctx.achado("decisao", f"Cadastro recusou o proponente indicado ({pedido.get('proponente')}); "
                            f"a diária foi refeita com {self._parametro_verbas('proponente_substituto')} como proponente",
                            caso.id, agente=self.balcao.chave)
            r = cadastrar(substituto)
            resultados.append(r)
        if not r.ok or not r.ref:
            return resultados
        diaria = Diaria.objects.get(pk=int(r.ref.split(":")[1]))
        self.ctx.vincular_ref(caso, diaria)

        mapa = self._parametro_verbas("tipos_documento_pedido", padrao={}) or {}
        documentos = []
        for doc in caso.dados.get("documentos_do_pedido", []):
            if not mapa.get(doc["modelo"]):
                self.ctx.achado("documento_sem_tipo", f"'{doc['modelo']}' ({doc['arquivo']}) sem tipo de documento "
                                "na solicitação", caso.id, ref_de(diaria), self.balcao.chave)
                continue
            documentos.append((mapa[doc["modelo"]], doc["arquivo"],
                               pdf_do_documento(doc["modelo"], doc.get("campos", {}), caso.id)))
        if documentos:
            rd = self.balcao.anexar_documentos_diaria(diaria, documentos)
            rd.dados["caso"] = caso.id
            resultados.append(rd)

        de_carro = [t for t in trechos if (meios.get(t.get("meio")) and meios[t["meio"]].gera_reembolso_combustivel)]
        if de_carro:
            rr = self.balcao.pedir_reembolso(diaria, de_carro)
            rr.dados["caso"] = caso.id
            resultados.append(rr)
            if rr.ok and rr.ref:
                self.ctx.vincular_ref(caso, ReembolsoCombustivel.objects.get(pk=int(rr.ref.split(":")[1])))
        rs = self.balcao.solicitar_diaria(diaria)
        rs.dados["caso"] = caso.id
        resultados.append(rs)
        exigido = re.search(r'anexe o documento "([^"]+)"', rs.resposta.resumo() if rs.resposta else "")
        if not rs.ok and exigido and not self.balcao.diaria_oferece_upload(diaria):
            self.ctx.achado("sem_tela", f"A diária exige o documento '{exigido.group(1)}' para ser solicitada, mas "
                            "nenhuma tela da diária permite anexar documentos a ela", caso.id, ref_de(diaria),
                            self.balcao.chave)
        elif not rs.ok and exigido:
            resultados.extend(self._buscar_documento_exigido(caso, diaria, exigido.group(1)))
        return resultados

    def _buscar_documento_exigido(self, caso: Caso, diaria, tipo_exigido: str) -> list:
        """O sistema pediu um documento para solicitar a diária: o servidor pede a quem emite, anexa e tenta de novo."""
        achado = resposta_do_mundo(caso, tipo_exigido)
        anexo = (achado[1].get("anexo") if achado else None) or None
        mapa = self._parametro_verbas("tipos_documento_pedido", padrao={}) or {}
        if not anexo or mapa.get(anexo["modelo"], "").lower() != tipo_exigido.lower():
            self.ctx.achado("aguardando_providencia", f"A diária exige '{tipo_exigido}' e o servidor não tem como "
                            "obter o documento", caso.id, ref_de(diaria), self.balcao.chave)
            return []
        self.ctx.achado("contato_externo", f"Pediu a {achado[0]} o documento exigido: "
                        f"\"{achado[1].get('resposta', '')}\"", caso.id, ref_de(diaria), self.balcao.chave)
        rd = self.balcao.anexar_documentos_diaria(diaria, [(mapa[anexo["modelo"]], anexo["arquivo"], pdf_do_documento(
            anexo["modelo"], anexo.get("campos", {}), caso.id))])
        rd.dados["caso"] = caso.id
        resultados = [rd]
        if rd.ok:
            diaria.refresh_from_db()
            rs = self.balcao.solicitar_diaria(diaria)
            rs.dados["caso"] = caso.id
            resultados.append(rs)
        return resultados

    def _prestar_contas(self) -> list:
        resultados = []
        diarias = Diaria.objects.filter(beneficiario__usuario=self.balcao.usuario, estado=EstadoVerba.PAGA)
        for diaria in diarias:
            prestacao = PrestacaoContasDiaria.objects.filter(diaria=diaria).first()
            if prestacao is not None and prestacao.estado != PrestacaoContasDiaria.ESTADO_ABERTA:
                continue  # sem prestação ainda: a tela da prestação a abre no primeiro acesso
            caso = self.ctx.acervo.casos.get(self.ctx.caso_da_ref.get(ref_de(diaria), ""))
            depois = (caso.dados.get("depois_da_viagem") if caso else None) or {}
            if not depois or (depois.get("data") and self.ctx.dia < depois["data"]):
                continue
            if diaria.pk not in self.prestacoes_enviadas:
                mapa = self._parametro_verbas("tipos_documento_prestacao", padrao={}) or {}
                documentos = []
                for doc in depois.get("documentos", []):
                    tipo = mapa.get(doc["modelo"])
                    if not tipo:
                        self.ctx.achado("documento_sem_tipo", f"'{doc['modelo']}' ({doc['arquivo']}) sem tipo de "
                                        "documento na prestação", caso.id, ref_de(diaria), self.balcao.chave)
                        continue
                    documentos.append((tipo, doc["arquivo"], pdf_do_documento(doc["modelo"], doc.get("campos", {}),
                                                                              caso.id)))
                if depois.get("observacao_do_beneficiario"):
                    self.ctx.achado("observacao_do_beneficiario", depois["observacao_do_beneficiario"], caso.id,
                                    ref_de(diaria), self.balcao.chave)
                self.prestacoes_enviadas.add(diaria.pk)
                if documentos:
                    r = self.balcao.anexar_comprovantes_prestacao(diaria, documentos)
                    r.dados["caso"] = caso.id
                    resultados.append(r)
            if not PrestacaoContasDiaria.objects.filter(diaria=diaria).exists():
                continue
            if prestacao is not None and not self._atender_devolucao(prestacao, caso, resultados):
                continue
            r = self.balcao.encerrar_prestacao(diaria)
            r.dados["caso"] = caso.id
            resultados.append(r)
        return resultados

    def _atender_devolucao(self, prestacao, caso, resultados) -> bool:
        """Prestação devolvida para correção: pede a quem pode resolver o que o analista apontou.

        Devolve True quando dá para reenviar (não houve devolução ou o documento pedido chegou).
        """
        devolucao = ultima_devolucao(prestacao)
        if devolucao is None:
            return True
        if devolucao.pk in self.devolucoes_atendidas:
            return self.devolucoes_atendidas[devolucao.pk]
        achado = resposta_do_mundo(caso, devolucao.justificativa)
        anexo = (achado[1].get("anexo") if achado else None) or None
        tipo = (self._parametro_verbas("tipos_documento_prestacao", padrao={}) or {}).get(anexo["modelo"]) if anexo else None
        if not anexo or not tipo:
            self.devolucoes_atendidas[devolucao.pk] = False
            self.ctx.achado("aguardando_providencia", "Prestação devolvida e o beneficiário não tem como atender "
                            f"(\"{devolucao.justificativa}\")", caso.id, ref_de(prestacao), self.balcao.chave)
            return False
        self.ctx.achado("contato_externo", f"Pediu a {achado[0]} o que o analista apontou: "
                        f"\"{achado[1].get('resposta', '')}\"", caso.id, ref_de(prestacao), self.balcao.chave)
        r = self.balcao.anexar_comprovantes_prestacao(
            prestacao.diaria, [(tipo, anexo["arquivo"], pdf_do_documento(anexo["modelo"], anexo.get("campos", {}),
                                                                         caso.id))])
        r.dados["caso"] = caso.id
        resultados.append(r)
        self.devolucoes_atendidas[devolucao.pk] = r.ok
        return r.ok

    # O proponente autoriza as diárias em que foi indicado (ingênuo: sem conferir conflito de datas).
    def autorizar_diarias(self) -> list:
        resultados = []
        for diaria in Diaria.objects.filter(proponente=self.balcao.usuario, estado=EstadoVerba.SOLICITADA):
            if "autorizar" in self.balcao.acoes_disponiveis(diaria):
                r = self.balcao.autorizar_diaria(diaria)
                r.dados["caso"] = self.ctx.caso_da_ref.get(ref_de(diaria), "")
                resultados.append(r)
        return resultados


class TrabalhoDeVerbas:
    """Contas a pagar nas verbas: cálculo do reembolso, revisão, agrupamento e análise da prestação."""

    def tratar_verbas(self) -> list:
        resultados = []
        for reembolso in ReembolsoCombustivel.objects.filter(
                estado__in=[EstadoVerba.SOLICITADA, EstadoVerba.APROVADA], diaria__isnull=False):
            if not reembolso.calculo_informado:
                resultados.extend(self._calcular_reembolso(reembolso))
        for tipo, modelo in (("diaria", Diaria), ("reembolso", ReembolsoCombustivel)):
            for verba in modelo.objects.filter(estado=EstadoVerba.APROVADA):
                if "revisar" in self.balcao.acoes_disponiveis(verba):
                    resultados.append(self._com_caso(self.balcao.revisar_verba(tipo, verba)))
            for verba in modelo.objects.filter(estado=EstadoVerba.REVISADA, processo__isnull=True):
                r = self._com_caso(self.balcao.agrupar_verba(tipo, verba))
                verba.refresh_from_db()
                if verba.processo_id:
                    r.ok = True  # reembolso vai ao processo sem mudar de estado (paga com o processo)
                    caso = self.ctx.acervo.casos.get(self.ctx.caso_da_ref.get(ref_de(verba), ""))
                    if caso and verba.processo_id not in self.ctx.processos_do_caso.get(caso.id, []):
                        self.ctx.vincular(caso, verba.processo)
                resultados.append(r)
        if self.ctx.ia and self.ctx.ia.ativo("analista_prestacao"):
            from .agentes import trabalho_do_analista

            return resultados + trabalho_do_analista(self)
        for prestacao in PrestacaoContasDiaria.objects.filter(estado=PrestacaoContasDiaria.ESTADO_ENCERRADA):
            if "aceitar" in self.balcao.acoes_disponiveis(prestacao):
                r = self.balcao.aceitar_prestacao(prestacao)
                r.dados["caso"] = self.ctx.caso_da_ref.get(ref_de(prestacao.diaria), "")
                resultados.append(r)
        return resultados

    def _com_caso(self, resultado):
        resultado.dados["caso"] = self.ctx.caso_da_ref.get(resultado.ref, "")
        return resultado

    def _calcular_reembolso(self, reembolso) -> list:
        caso_id = self.ctx.caso_da_ref.get(ref_de(reembolso), "")
        combustivel = self.ctx.acervo.parametros.get("combustivel", {})
        distancias = self.ctx.acervo.parametros.get("distancias_rodoviarias_km", {}) or {}
        km = Decimal(0)
        for trecho in reembolso.trechos.order_by("ordem"):
            chave = next((k for k in distancias if set(k.split("-")) == {trecho.origem, trecho.destino}), None)
            if chave is None:
                self.ctx.achado("dado_ausente", f"Distância {trecho.origem}–{trecho.destino} não está no acervo "
                                "(o operador não teria como conferir no mapa)", caso_id, ref_de(reembolso),
                                self.balcao.chave)
                return []
            km += Decimal(str(distancias[chave]))
        mes = reembolso.trechos.order_by("ordem").first().data.strftime("%Y-%m")
        preco = (combustivel.get("preco_medio_gasolina_sc") or {}).get(mes)
        if preco is None:
            self.ctx.achado("dado_ausente", f"Preço médio da gasolina de {mes} não está no acervo", caso_id,
                            ref_de(reembolso), self.balcao.chave)
            return []
        limitrofes = self.ctx.acervo.parametros.get("municipios_limitrofes", {}) or {}
        limitrofe = any(t.destino in (limitrofes.get(t.origem) or []) or t.origem in (limitrofes.get(t.destino) or [])
                        for t in reembolso.trechos.all())
        r = self.balcao.informar_calculo_reembolso(reembolso, preco=Decimal(str(preco)),
                                                    km=km.quantize(Decimal(1), rounding=ROUND_HALF_UP),
                                                    nao_limitrofe=not limitrofe)
        r.dados.update({"caso": caso_id, "km": str(km), "preco": str(preco)})
        resultados = [r]
        recusa = r.resposta.resumo() if r.resposta and not r.ok else ""
        if recusa and ("só é devido" in recusa or "limítrofe" in recusa):
            # Regra da instalação nega o reembolso: o operador cancela com o motivo (não fica parado na fila).
            rc = self.balcao.cancelar_reembolso(reembolso, f"Reembolso indevido pela regra da instalação: {recusa}"[:500])
            rc.dados["caso"] = caso_id
            resultados.append(rc)
        return resultados
