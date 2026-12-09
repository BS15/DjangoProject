"""Sistema de processos falso: um "1Doc" de mentira, guardado no banco, para testes e desenvolvimento.

Simula o que importa para o GeCap: demandas que chegam (e reenvios), aceite e devolução, registro do
processo no mesmo processo da demanda ou num novo, apenso, documentos complementares, parecer que é
assinado depois, busca pelo número GeCap e falhas programadas (fora do ar, resposta perdida).

Falhas programadas (testes): ``SistemaProcessosFalso.programar_falha("registrar_processo")`` faz a
próxima chamada levantar ``ErroTemporario``; ``programar_falha("registrar_processo", depois=True)``
registra e só então falha (a resposta "se perdeu": o reenvio precisa achar o registro pelo número).
"""

from __future__ import annotations

import base64
import hashlib

from django.db import transaction
from django.utils import timezone

from commons.integracoes.models import RegistroSistemaFalso

from .base import ErroIntegracao, ErroTemporario
from .dtos import (
    DemandaExterna,
    DocumentoExterno,
    ProtocoloExterno,
    RegistroExterno,
    SaudeIntegracao,
    SituacaoParecer,
)

_FALHAS: list[tuple[str, bool]] = []
ASSUNTO_FINANCEIRO = "PAGAMENTO"


def _sha256(conteudo: bytes) -> str:
    return hashlib.sha256(conteudo).hexdigest()


def _historico(registro, evento, **dados):
    registro.historico = [*registro.historico, {"evento": evento, "quando": timezone.now().isoformat(), **dados}]


class SistemaProcessosFalso:
    nome = "falso"
    ativo = True

    # ------------------------------------------------------------------------------- utilitários
    @classmethod
    def programar_falha(cls, metodo: str, *, depois: bool = False) -> None:
        _FALHAS.append((metodo, depois))

    @classmethod
    def limpar_falhas(cls) -> None:
        _FALHAS.clear()

    @staticmethod
    def _falhar_se_programado(metodo: str, *, depois: bool) -> None:
        for i, (nome, quando) in enumerate(_FALHAS):
            if nome == metodo and quando == depois:
                _FALHAS.pop(i)
                raise ErroTemporario(f"Falha simulada em {metodo} (sistema falso).")

    @staticmethod
    def _novo_registro(**campos) -> RegistroSistemaFalso:
        with transaction.atomic():
            seq = RegistroSistemaFalso.objects.count() + 1
            while RegistroSistemaFalso.objects.filter(identificador=f"F-{seq}").exists():
                seq += 1
            return RegistroSistemaFalso.objects.create(
                identificador=f"F-{seq}", protocolo=f"{timezone.localdate().year}/{seq:06d}", **campos)

    @staticmethod
    def _obter(identificador: str) -> RegistroSistemaFalso:
        registro = RegistroSistemaFalso.objects.filter(identificador=identificador).first()
        if registro is None:
            raise ErroIntegracao(f"Registro {identificador} não existe no sistema falso.")
        return registro

    @staticmethod
    def _documento(nome: str, conteudo: bytes, n: int) -> dict:
        return {"id": f"D{n}", "nome": nome, "sha256": _sha256(conteudo),
                "conteudo_b64": base64.b64encode(conteudo).decode()}

    # --- simulação do lado de lá (testes, tela Integrações em desenvolvimento) ----------------
    @classmethod
    def criar_demanda(cls, *, assunto: str, remetente: str, documentos: list[tuple[str, bytes]],
                      setor: str = "Protocolo", metadados: dict | None = None) -> RegistroSistemaFalso:
        registro = cls._novo_registro(situacao="demanda", assunto=assunto, remetente=remetente, setor=setor,
                                      metadados=metadados or {})
        registro.documentos = [cls._documento(nome, conteudo, i + 1) for i, (nome, conteudo) in enumerate(documentos)]
        _historico(registro, "demanda_criada")
        registro.save()
        return registro

    @classmethod
    def reenviar_demanda(cls, identificador: str, documentos: list[tuple[str, bytes]]) -> RegistroSistemaFalso:
        registro = cls._obter(identificador)
        n = len(registro.documentos)
        registro.documentos = [*registro.documentos,
                               *[cls._documento(nome, c, n + i + 1) for i, (nome, c) in enumerate(documentos)]]
        registro.situacao = "reenviada"
        _historico(registro, "reenviada")
        registro.save()
        return registro

    @classmethod
    def assinar_parecer(cls, identificador: str, *, numero: str, pdf: bytes) -> None:
        registro = cls._obter(identificador)
        registro.situacao = "assinado"
        registro.metadados = {**registro.metadados, "numero": numero,
                              "pdf_assinado_b64": base64.b64encode(pdf).decode()}
        _historico(registro, "parecer_assinado", numero=numero)
        registro.save()

    # ------------------------------------------------------------------------------------ entrada
    def listar_demandas(self, desde):
        qs = RegistroSistemaFalso.objects.filter(tipo="processo", situacao__in=["demanda", "reenviada"])
        if desde:
            qs = qs.filter(atualizado_em__gte=desde)
        return [self._demanda_dto(r) for r in qs]

    def obter_demanda(self, demanda_id):
        registro = RegistroSistemaFalso.objects.filter(identificador=demanda_id).first()
        return self._demanda_dto(registro) if registro else None

    @staticmethod
    def _demanda_dto(r: RegistroSistemaFalso) -> DemandaExterna:
        return DemandaExterna(
            id=r.identificador, protocolo=r.protocolo, assunto=r.assunto, remetente=r.remetente,
            setor_origem=r.setor, recebida_em=r.criado_em.date(),
            documentos=tuple(DocumentoExterno(id=d["id"], nome=d["nome"], sha256=d["sha256"]) for d in r.documentos),
            metadados=dict(r.metadados), reenvio=r.situacao == "reenviada",
        )

    def baixar_documento(self, demanda_id, documento_id):
        registro = self._obter(demanda_id)
        for doc in registro.documentos:
            if doc["id"] == documento_id:
                return base64.b64decode(doc["conteudo_b64"])
        raise ErroIntegracao(f"Documento {documento_id} não existe na demanda {demanda_id}.")

    def confirmar_aceite(self, demanda_id, *, referencia_gecap, url_gecap):
        self._falhar_se_programado("confirmar_aceite", depois=False)
        registro = self._obter(demanda_id)
        registro.situacao = "em_tramitacao_gecap"
        registro.numero_gecap = registro.numero_gecap or referencia_gecap
        _historico(registro, "aceita_no_gecap", referencia=referencia_gecap, url=url_gecap)
        registro.save()

    def devolver_demanda(self, demanda_id, *, justificativa):
        self._falhar_se_programado("devolver_demanda", depois=False)
        registro = self._obter(demanda_id)
        registro.situacao = "devolvida"
        _historico(registro, "devolvida", justificativa=justificativa)
        registro.save()

    # -------------------------------------------------------------------------------------- saída
    def buscar_por_numero_gecap(self, numero_gecap):
        r = RegistroSistemaFalso.objects.filter(numero_gecap=numero_gecap, situacao__in=["registrado", "cancelado"]) \
            .first()
        return ProtocoloExterno(r.identificador, r.protocolo, hash_registrado=r.metadados.get("hash", "")) if r else None

    def registrar_processo(self, registro):
        self._falhar_se_programado("registrar_processo", depois=False)
        if registro.chave_idempotencia:  # o mesmo envio repetido devolve o mesmo registro
            for r in RegistroSistemaFalso.objects.filter(tipo="processo").exclude(chaves_idempotencia=[]):
                if registro.chave_idempotencia in r.chaves_idempotencia:
                    return ProtocoloExterno(r.identificador, r.protocolo, hash_registrado=r.metadados.get("hash", ""))
        if registro.protocolo_origem:
            alvo = self._obter(registro.protocolo_origem)  # a demanda veio daqui: registra no MESMO processo
        else:
            alvo = self._novo_registro(situacao="novo", assunto=registro.assunto, remetente="GeCap")
        if alvo.numero_gecap and alvo.numero_gecap != registro.numero_gecap:
            raise ErroIntegracao(f"O processo {alvo.protocolo} já corresponde a {alvo.numero_gecap}.")
        alvo.numero_gecap = registro.numero_gecap
        alvo.situacao = "cancelado" if registro.situacao == "cancelado" else "registrado"
        alvo.metadados = {
            **alvo.metadados, "assunto_financeiro": True, "uuid": registro.uuid,
            "credor_documento": registro.credor_documento, "credor_nome": registro.credor_nome,
            "valor_liquido": str(registro.valor_liquido), "situacao_gecap": registro.situacao,
            "hash": registro.pdf.sha256, "manifesto": list(registro.manifesto),
        }
        alvo.documentos = [*alvo.documentos, {"id": f"D{len(alvo.documentos) + 1}", "nome": registro.pdf.nome,
                                              "sha256": registro.pdf.sha256}]
        if registro.chave_idempotencia:
            alvo.chaves_idempotencia = [*alvo.chaves_idempotencia, registro.chave_idempotencia]
        _historico(alvo, "registrado", numero_gecap=registro.numero_gecap)
        alvo.save()
        self._falhar_se_programado("registrar_processo", depois=True)
        return ProtocoloExterno(alvo.identificador, alvo.protocolo, hash_registrado=registro.pdf.sha256)

    def apensar(self, principal_id, demanda_id, *, referencia_gecap):
        principal, demanda = self._obter(principal_id), self._obter(demanda_id)
        demanda.situacao = "apensada"
        demanda.vinculado_a = principal.identificador
        _historico(demanda, "apensada", principal=principal.protocolo, referencia=referencia_gecap)
        demanda.save()
        _historico(principal, "apenso_recebido", demanda=demanda.protocolo)
        principal.save()

    def anexar_documento(self, identificador, documento):
        self._falhar_se_programado("anexar_documento", depois=False)
        registro = self._obter(identificador)
        registro.documentos = [*registro.documentos, {"id": f"D{len(registro.documentos) + 1}", "nome": documento.nome,
                                                      "sha256": documento.sha256, "descricao": documento.descricao}]
        _historico(registro, "documento_anexado", nome=documento.nome)
        registro.save()

    def registrar_parecer(self, parecer):
        self._falhar_se_programado("registrar_parecer", depois=False)
        existente = RegistroSistemaFalso.objects.filter(tipo="parecer", numero_gecap=parecer.reuniao).first()
        if existente:
            return ProtocoloExterno(existente.identificador, existente.protocolo)
        registro = self._novo_registro(tipo="parecer", situacao="aguardando_assinatura", numero_gecap=parecer.reuniao,
                                       assunto=f"Parecer do Conselho Fiscal - {parecer.periodo}", remetente="GeCap")
        registro.metadados = {"processos": list(parecer.processos)}
        registro.documentos = [{"id": "D1", "nome": parecer.minuta.nome, "sha256": parecer.minuta.sha256},
                               {"id": "D2", "nome": parecer.dossie.nome, "sha256": parecer.dossie.sha256}]
        registro.save()
        self._falhar_se_programado("registrar_parecer", depois=True)  # registrou, mas a resposta se perdeu
        return ProtocoloExterno(registro.identificador, registro.protocolo)

    def consultar_parecer(self, identificador):
        self._falhar_se_programado("consultar_parecer", depois=False)
        registro = self._obter(identificador)
        if registro.situacao != "assinado":
            return SituacaoParecer(assinado=False)
        return SituacaoParecer(assinado=True, numero=registro.metadados.get("numero", ""),
                               pdf_assinado=base64.b64decode(registro.metadados.get("pdf_assinado_b64", "")),
                               assinado_em=registro.atualizado_em)

    # ---------------------------------------------------------------------------- conciliação
    @staticmethod
    def _registro_dto(r: RegistroSistemaFalso) -> RegistroExterno:
        return RegistroExterno(identificador=r.identificador, protocolo=r.protocolo, numero_gecap=r.numero_gecap,
                               situacao=r.situacao, metadados=dict(r.metadados),
                               hash_documento=r.metadados.get("hash", ""))

    def consultar_processo(self, identificador):
        r = RegistroSistemaFalso.objects.filter(identificador=identificador).first()
        return self._registro_dto(r) if r else None

    def listar_processos_financeiros(self):
        return [self._registro_dto(r) for r in RegistroSistemaFalso.objects.filter(tipo="processo")
                if r.metadados.get("assunto_financeiro") or r.situacao in ("registrado", "cancelado")]

    def verificar_conexao(self):
        return SaudeIntegracao(ok=True, mensagem="Sistema de processos falso (desenvolvimento/testes).")


__all__ = ["ASSUNTO_FINANCEIRO", "SistemaProcessosFalso"]
