from __future__ import annotations

import unicodedata

from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand
from django.db import transaction

from apps.pagamentos.domain_models import (
    FormasDePagamento,
    SubtiposDePagamento,
    TiposDeDocumento,
    TiposDePagamento,
)

FORMAS_PAGAMENTO_CANONICAS = [
    "GERENCIADOR/BOLETO BANCÁRIO",
    "TRANSFERÊNCIA (TED)",
    "PIX",
    "REMESSA BANCÁRIA",
    "CARTÃO PRÉ-PAGO",
]

# Tipos de pagamento canônicos. Os cinco primeiros são buscados por nome no código
# (ex.: "VERBAS INDENIZATÓRIAS", "IMPOSTOS", "SUPRIMENTO DE FUNDOS") e não podem ser renomeados.
# Os demais seguem o Plano de Classificação Documental de Contas a Pagar de um conselho
# profissional e ainda não têm regra própria no código.
# Atenção: nomes novos não podem conter "IMPOSTO" nem "SUPRIMENTO", porque validators.py
# aplica regras específicas a qualquer tipo cujo nome contenha esses termos.
TIPOS_PAGAMENTO_CANONICOS = [
    "CONTAS FIXAS",
    "IMPOSTOS",
    "VERBAS INDENIZATÓRIAS",
    "REMUNERAÇÃO",
    "SUPRIMENTO DE FUNDOS",
    "COMPRAS EVENTUAIS",
    "ENCARGOS DA FOLHA",
    "REPASSES",
    "RESTITUIÇÕES",
    "CONSIGNAÇÕES",
    "CAUÇÕES E GARANTIAS",
    "SENTENÇAS JUDICIAIS",
    "CUSTAS E TARIFAS",
    # Parcela de contrato paga por medição ou etapa do cronograma (Lei 14.133, arts. 92, V e VI, e
    # 145): o processo informa o contrato (cadastro Contratos) e o número da parcela.
    "PARCELAS DE CONTRATO",
]

# Documentos gerais (sem tipo), oferecidos a qualquer processo. O código os busca pelo nome
# sem filtrar o tipo (empenho, comprovante de pagamento, NF), então cada nome deve existir
# uma única vez no catálogo. "DOCUMENTOS ORÇAMENTÁRIOS" reúne Nota de Empenho e de Liquidação.
DOCUMENTOS_GERAIS_CANONICOS = [
    "DOCUMENTOS ORÇAMENTÁRIOS",
    "NOTA FISCAL (NF)",
    "COMPROVANTE DE PAGAMENTO",
]

# Documentos semeados por tipo, oferecidos a todo processo do tipo. IMPOSTOS e SUPRIMENTO DE
# FUNDOS ficam de fora: seus documentos são criados pelos próprios módulos (retencoes,
# suprimentos) com nomes fixos no código. Em VERBAS INDENIZATÓRIAS entram só os comprovantes.
def _documentos_da_instalacao_para_verbas():
    from django.conf import settings

    nome = (getattr(settings, "VERBAS_DOCUMENTO_EXIGIDO_FORA_JURISDICAO", "") or "").strip().upper()
    return [nome] if nome else []


DOCUMENTOS_POR_TIPO_CANONICOS = {
    # Verbas: os documentos gerados pelo sistema (PCD, SCD, termo, recibos) são criados pelo
    # módulo com nomes fixos; aqui ficam só os comprovantes que o beneficiário anexa na prestação
    # de contas da diária e no reembolso de combustível.
    "VERBAS INDENIZATÓRIAS": [
        "COMPROVANTE DE HOSPEDAGEM",
        "COMPROVANTE DE DESLOCAMENTO (BILHETE, CARTÃO DE EMBARQUE, PEDÁGIO)",
        "COMPROVANTE DE PARTICIPAÇÃO (CERTIFICADO, ATA, LISTA DE PRESENÇA)",
        "CUPOM FISCAL DE COMBUSTÍVEL",
        "RELATÓRIO DE VIAGEM",
        "ROTA CONSULTADA EM SERVIÇO DE MAPAS (PRINT)",
    ],
    "CONTAS FIXAS": [
        "BOLETO BANCÁRIO",
        "FATURA",
        "RELATÓRIO",
        "ORDEM DE COMPRA (OC)",
        "CONSULTA DE ADESÃO AO SIMPLES NACIONAL E MEI",
        "CERTIDÕES DE REGULARIDADE (CND FEDERAL, CRF/FGTS, CNDT)",
    ],
    "COMPRAS EVENTUAIS": [
        "ORDEM DE COMPRA (OC)",
        "BOLETO BANCÁRIO",
        "CONSULTA DE ADESÃO AO SIMPLES NACIONAL E MEI",
        "CERTIDÕES DE REGULARIDADE (CND FEDERAL, CRF/FGTS, CNDT)",
    ],
    "PARCELAS DE CONTRATO": [
        "BOLETIM DE MEDIÇÃO",
        "TERMO DE RECEBIMENTO PROVISÓRIO (ATESTE DA ETAPA)",
        "BOLETO BANCÁRIO",
        "CONSULTA DE ADESÃO AO SIMPLES NACIONAL E MEI",
        "CERTIDÕES DE REGULARIDADE (CND FEDERAL, CRF/FGTS, CNDT)",
    ],
    "REMUNERAÇÃO": [
        "COMPROVANTE DE PAGAMENTO (REMESSA)",
    ],
    "ENCARGOS DA FOLHA": [
        "GUIA DE PAGAMENTO",
        "RELAÇÃO DA FOLHA (RH)",
    ],
    "REPASSES": [
        "RECIBO",
    ],
    "RESTITUIÇÕES": [
        "PROTOCOLO DO REQUERIMENTO",
        "FICHA CADASTRAL",
        "REQUERIMENTO",
        "PARECER JURÍDICO",
        "DESPACHO DO TESOUREIRO",
    ],
    "CONSIGNAÇÕES": [
        "RELAÇÃO DE DESCONTOS EM FOLHA (RH)",
    ],
    "CAUÇÕES E GARANTIAS": [
        "COMPROVANTE DE DEPÓSITO DA CAUÇÃO",
        "TERMO DE RECEBIMENTO DEFINITIVO DO CONTRATO",
        "REQUERIMENTO DE DEVOLUÇÃO",
        "DESPACHO DE AUTORIZAÇÃO",
    ],
    "SENTENÇAS JUDICIAIS": [
        "DECISÃO JUDICIAL",
        "PARECER JURÍDICO",
    ],
}

# Subtipos por tipo, cada um com os documentos que só ele exige (somados aos do tipo e aos
# gerais). Segue o plano de classificação documental; a natureza da despesa (telefonia,
# imóvel etc.) não vira subtipo: é etiqueta ou elemento de despesa. VERBAS INDENIZATÓRIAS e
# SUPRIMENTO DE FUNDOS não têm subtipos: seus processos nascem nos próprios módulos, e um
# processo de verbas pode juntar várias naturezas.
SUBTIPOS_PAGAMENTO_CANONICOS = {
    # O processo de recolhimento recebe o subtipo configurado no código de imposto
    # (CodigosImposto.subtipo_pagamento). Sem ele, códigos da EFD-Reinf seguem a série:
    # S2000 → INSS DE TERCEIROS, S4000 → TRIBUTOS FEDERAIS. Cada prefeitura tem a sua guia de
    # ISS, então tem o seu subtipo "ISS - <município>": os municípios são da instalação
    # (settings.IMPOSTOS_MUNICIPIOS_ISS), ver subtipos_pagamento().
    "IMPOSTOS": {
        "TRIBUTOS FEDERAIS": [],
        "INSS DE TERCEIROS": [],
    },
    "ENCARGOS DA FOLHA": {
        "FGTS": [],
        "INSS": [],
        "IRRF SOBRE A FOLHA": [],
        "PASEP": [],
    },
    "REMUNERAÇÃO": {
        "SALÁRIO": ["RELAÇÃO DE FUNCIONÁRIOS (RH)"],
        "BOLSA ESTÁGIO": ["RELAÇÃO DE FUNCIONÁRIOS (RH)", "RECIBO"],
        "FÉRIAS": ["RECIBO DE FÉRIAS (RH)"],
        "13º SALÁRIO - ADIANTAMENTO": ["RELATÓRIO DE 13º SALÁRIO (RH)", "RECIBO"],
        "13º SALÁRIO - 2ª PARCELA": ["RELATÓRIO DE 13º SALÁRIO (RH)"],
        "RESCISÃO": ["TERMO DE RESCISÃO (TRCT)"],
    },
    "REPASSES": {
        "HONORÁRIOS ADVOCATÍCIOS": [
            "SOLICITAÇÃO DE REPASSE DA PROCURADORIA JURÍDICA",
            "RELATÓRIO DE RECEBIMENTOS",
        ],
        "COTA-PARTE COFECI": ["RELATÓRIO DE COMPARTILHAMENTO", "OUTROS RELATÓRIOS"],
    },
    "CONSIGNAÇÕES": {
        "CONTRIBUIÇÃO SINDICAL": ["GUIA OU BOLETO DA CONSIGNATÁRIA"],
        "EMPRÉSTIMO CONSIGNADO": ["GUIA OU BOLETO DA CONSIGNATÁRIA"],
        "PENSÃO ALIMENTÍCIA": ["DECISÃO JUDICIAL DE PENSÃO ALIMENTÍCIA"],
    },
    "SENTENÇAS JUDICIAIS": {
        "PRECATÓRIO": ["OFÍCIO REQUISITÓRIO"],
        "REQUISIÇÃO DE PEQUENO VALOR (RPV)": ["OFÍCIO REQUISITÓRIO"],
        "DEPÓSITO JUDICIAL": ["GUIA DE DEPÓSITO JUDICIAL"],
    },
    "CUSTAS E TARIFAS": {
        "CUSTAS JUDICIAIS E CARTORÁRIAS": ["GUIA DE CUSTAS OU EMOLUMENTOS"],
        "TARIFAS BANCÁRIAS": ["EXTRATO BANCÁRIO", "DEMONSTRATIVO DE TARIFAS"],
    },
}

def subtipos_pagamento():
    """Subtipos canônicos mais um "ISS - <município>" de IMPOSTOS por município configurado na instalação."""
    from django.conf import settings

    subtipos = {tipo: dict(itens) for tipo, itens in SUBTIPOS_PAGAMENTO_CANONICOS.items()}
    for municipio in getattr(settings, "IMPOSTOS_MUNICIPIOS_ISS", []) or []:
        subtipos["IMPOSTOS"][f"ISS - {municipio.strip().upper()}"] = []
    return subtipos


GRUPOS_PERMISSOES = {
    "FUNCIONARIO(A) CONTAS A PAGAR": [
        "pagamentos.pode_visualizar_processos_pagamento",
        "pagamentos.pode_editar_processos_pagamento",
        "pagamentos.operador_contas_a_pagar",
        "pagamentos.pode_arquivar",
        "suprimentos.acesso_backoffice",
        "suprimentos.pode_gerenciar_concessao_suprimento",
        "suprimentos.pode_gerir_prestacao_contas_suprimento",
        "verbas_indenizatorias.pode_agrupar_verbas",
        "verbas_indenizatorias.pode_gerenciar_processos_verbas",
        "verbas_indenizatorias.pode_criar_diarias",
        "verbas_indenizatorias.pode_gerenciar_diarias",
        "verbas_indenizatorias.pode_importar_diarias",
        "verbas_indenizatorias.pode_sincronizar_diarias_siscac",
        "verbas_indenizatorias.pode_gerenciar_reembolsos",
        "verbas_indenizatorias.pode_gerenciar_jetons",
        "verbas_indenizatorias.pode_gerenciar_auxilios",
        "verbas_indenizatorias.analisar_prestacao_contas",
        "verbas_indenizatorias.pode_visualizar_verbas",
        "verbas_indenizatorias.visualizar_prestacao_contas",
    ],
    "SUPERVISOR(A) CONTAS A PAGAR": [
        "pagamentos.pode_visualizar_processos_pagamento",
        "pagamentos.pode_editar_processos_pagamento",
        "pagamentos.operador_contas_a_pagar",
        "pagamentos.pode_aprovar_contingencia_supervisor",
        "pagamentos.pode_arquivar",
        "suprimentos.acesso_backoffice",
        "suprimentos.pode_gerenciar_concessao_suprimento",
        "suprimentos.pode_gerir_prestacao_contas_suprimento",
        "verbas_indenizatorias.pode_agrupar_verbas",
        "verbas_indenizatorias.pode_gerenciar_processos_verbas",
        "verbas_indenizatorias.pode_criar_diarias",
        "verbas_indenizatorias.pode_gerenciar_diarias",
        "verbas_indenizatorias.pode_importar_diarias",
        "verbas_indenizatorias.pode_sincronizar_diarias_siscac",
        "verbas_indenizatorias.pode_gerenciar_reembolsos",
        "verbas_indenizatorias.pode_gerenciar_jetons",
        "verbas_indenizatorias.pode_gerenciar_auxilios",
        "verbas_indenizatorias.analisar_prestacao_contas",
        "verbas_indenizatorias.pode_visualizar_verbas",
        "verbas_indenizatorias.visualizar_prestacao_contas",
        "retencoes.pode_visualizar_retencoes",
    ],
    # Diárias: qualquer funcionário logado cadastra e solicita (sem grupo); o proponente autoriza.
    "ORDENADOR(A) DE DESPESA": [
        "pagamentos.pode_visualizar_processos_pagamento",
        "pagamentos.pode_autorizar_pagamento",
        # Proponente de diárias (presidência/diretoria): autoriza as diárias em que for indicado.
        "verbas_indenizatorias.pode_autorizar_diarias",
        "pagamentos.pode_aprovar_contingencia_ordenador",
    ],
    "CONTADOR(A)": [
        "pagamentos.pode_visualizar_processos_pagamento",
        "pagamentos.pode_contabilizar",
        "pagamentos.pode_revisar_contingencia_contadora",
        "retencoes.pode_visualizar_retencoes",
        "retencoes.pode_transmitir_reinf",
    ],
    "CONSELHEIRO(A) FISCAL": [
        "pagamentos.pode_visualizar_processos_pagamento",
        "pagamentos.pode_auditar_conselho",
        "pagamentos.pode_aprovar_contingencia_conselho",
        "retencoes.pode_visualizar_retencoes",
    ],
    # Fiscal de contrato: atesta só as notas em que foi designado (a tela de liquidação filtra
    # por pessoa). O grupo alimenta a lista de fiscais na gestão fiscal do processo.
    "FISCAL DE CONTRATO": [
        "pagamentos.pode_atestar_liquidacao",
    ],
    "OPERADOR(A) DE RETENÇÕES": [
        "retencoes.pode_visualizar_retencoes",
        "retencoes.pode_agrupar_retencoes",
        "retencoes.pode_registrar_recolhimento",
        "retencoes.pode_gerar_reinf",
        # Abre o processo de recolhimento criado pelo agrupamento (somente leitura).
        "pagamentos.pode_visualizar_processos_pagamento",
    ],
}

GRUPOS_LEGADOS_SUPRIMENTOS = [
    "OPERADOR(A) DE SUPRIMENTOS - DESPESAS",
    "OPERADOR(A) DE SUPRIMENTOS - ENCERRAMENTO",
    "GESTOR(A) DE PRESTACAO DE CONTAS DE SUPRIMENTO",
]



def _normalizar_rotulo(valor: str) -> str:
    """Normaliza texto para comparação sem acentos e case-insensitive."""
    sem_acentos = "".join(
        ch for ch in unicodedata.normalize("NFKD", valor or "") if not unicodedata.combining(ch)
    )
    return " ".join(sem_acentos.upper().split())


class Command(BaseCommand):
    help = "Executa setup headstart de catálogos financeiros e grupos/permissões."

    @transaction.atomic
    def handle(self, *args, **options):
        formas_criadas = 0
        formas_atualizadas = 0
        tipos_criados = 0
        tipos_atualizados = 0
        subtipos_criados = 0
        subtipos_atualizados = 0
        docs_criados = 0
        docs_atualizados = 0
        grupos_criados = 0
        grupos_atualizados = 0
        grupos_legados_removidos = 0
        permissoes_vinculadas = 0
        permissoes_ausentes = 0

        formas_existentes = list(FormasDePagamento.objects.all())
        for nome in FORMAS_PAGAMENTO_CANONICAS:
            forma = next(
                (f for f in formas_existentes if _normalizar_rotulo(f.forma_pagamento) == _normalizar_rotulo(nome)),
                None,
            )
            if forma is None:
                FormasDePagamento.objects.create(forma_pagamento=nome, ativo=True)
                formas_criadas += 1
                self.stdout.write(f"Forma criada: {nome}")
                continue

            mudou = False
            if forma.forma_pagamento != nome:
                forma.forma_pagamento = nome
                mudou = True
            if not forma.ativo:
                forma.ativo = True
                mudou = True
            if mudou:
                forma.save(update_fields=["forma_pagamento", "ativo"])
                formas_atualizadas += 1
                self.stdout.write(f"Forma atualizada: {nome}")

        tipos_existentes = list(TiposDePagamento.objects.all())
        for nome in TIPOS_PAGAMENTO_CANONICOS:
            tipo = next(
                (t for t in tipos_existentes if _normalizar_rotulo(t.tipo_pagamento) == _normalizar_rotulo(nome)),
                None,
            )
            if tipo is None:
                TiposDePagamento.objects.create(tipo_pagamento=nome, ativo=True)
                tipos_criados += 1
                self.stdout.write(f"Tipo de pagamento criado: {nome}")
                continue

            mudou = False
            if tipo.tipo_pagamento != nome:
                tipo.tipo_pagamento = nome
                mudou = True
            if not tipo.ativo:
                tipo.ativo = True
                mudou = True
            if mudou:
                tipo.save(update_fields=["tipo_pagamento", "ativo"])
                tipos_atualizados += 1
                self.stdout.write(f"Tipo de pagamento atualizado: {nome}")

        docs_existentes = list(TiposDeDocumento.objects.select_related("tipo_pagamento"))
        for nome_doc in DOCUMENTOS_GERAIS_CANONICOS:
            mesmos = [
                d for d in docs_existentes
                if _normalizar_rotulo(d.tipo_documento) == _normalizar_rotulo(nome_doc)
            ]
            if not mesmos:
                TiposDeDocumento.objects.create(tipo_pagamento=None, tipo_documento=nome_doc, ativo=True)
                docs_criados += 1
                self.stdout.write(f"Documento criado (geral): {nome_doc}")
                continue
            # Mantém um só registro, geral; duplicatas ligadas a tipos (seed antigo) são removidas,
            # pois a busca por nome sem tipo falharia com mais de um resultado.
            principal = next((d for d in mesmos if d.tipo_pagamento_id is None), mesmos[0])
            if (principal.tipo_pagamento_id, principal.tipo_documento, principal.ativo) != (None, nome_doc, True):
                principal.tipo_pagamento = None
                principal.tipo_documento = nome_doc
                principal.ativo = True
                principal.save(update_fields=["tipo_pagamento", "tipo_documento", "ativo"])
                docs_atualizados += 1
                self.stdout.write(f"Documento atualizado (geral): {nome_doc}")
            for duplicata in mesmos:
                if duplicata.pk != principal.pk:
                    self.stdout.write(self.style.WARNING(f"Documento duplicado removido: {duplicata}"))
                    duplicata.delete()
                    docs_existentes.remove(duplicata)
                    docs_atualizados += 1

        tipos_por_nome = {t.tipo_pagamento: t for t in TiposDePagamento.objects.filter(
            tipo_pagamento__in=TIPOS_PAGAMENTO_CANONICOS
        )}

        subtipos_por_tipo = subtipos_pagamento()
        subtipos_existentes = list(SubtiposDePagamento.objects.all())
        subtipos_por_chave = {}
        for nome_tipo, subtipos in subtipos_por_tipo.items():
            tipo = tipos_por_nome[nome_tipo]
            for nome_subtipo in subtipos:
                subtipo = next(
                    (
                        st for st in subtipos_existentes
                        if st.tipo_pagamento_id == tipo.id
                        and _normalizar_rotulo(st.subtipo_pagamento) == _normalizar_rotulo(nome_subtipo)
                    ),
                    None,
                )
                if subtipo is None:
                    subtipo = SubtiposDePagamento.objects.create(
                        tipo_pagamento=tipo, subtipo_pagamento=nome_subtipo, ativo=True
                    )
                    subtipos_criados += 1
                    self.stdout.write(f"Subtipo criado: {nome_tipo} / {nome_subtipo}")
                elif subtipo.subtipo_pagamento != nome_subtipo or not subtipo.ativo:
                    subtipo.subtipo_pagamento = nome_subtipo
                    subtipo.ativo = True
                    subtipo.save(update_fields=["subtipo_pagamento", "ativo"])
                    subtipos_atualizados += 1
                    self.stdout.write(f"Subtipo atualizado: {nome_tipo} / {nome_subtipo}")
                subtipos_por_chave[(nome_tipo, nome_subtipo)] = subtipo

        documentos_alvo = [
            (tipos_por_nome[nome_tipo], None, nome_doc)
            for nome_tipo, documentos in DOCUMENTOS_POR_TIPO_CANONICOS.items()
            for nome_doc in documentos
        ] + [
            # Documento que a instalação exige em diária fora da jurisdição (ex.: CRECI-SC, autorização do COFECI).
            (tipos_por_nome["VERBAS INDENIZATÓRIAS"], None, nome_doc)
            for nome_doc in _documentos_da_instalacao_para_verbas()
        ] + [
            (tipos_por_nome[nome_tipo], subtipos_por_chave[(nome_tipo, nome_subtipo)], nome_doc)
            for nome_tipo, subtipos in subtipos_por_tipo.items()
            for nome_subtipo, documentos in subtipos.items()
            for nome_doc in documentos
        ]
        for tipo, subtipo, nome_doc in documentos_alvo:
            subtipo_id = subtipo.id if subtipo else None
            rotulo = f"{tipo} / {subtipo}" if subtipo else str(tipo)
            doc_vinculado = next(
                (
                    d
                    for d in docs_existentes
                    if d.tipo_pagamento_id == tipo.id
                    and d.subtipo_pagamento_id == subtipo_id
                    and _normalizar_rotulo(d.tipo_documento) == _normalizar_rotulo(nome_doc)
                ),
                None,
            )
            if doc_vinculado:
                if doc_vinculado.tipo_documento != nome_doc or not doc_vinculado.ativo:
                    doc_vinculado.tipo_documento = nome_doc
                    doc_vinculado.ativo = True
                    doc_vinculado.save(update_fields=["tipo_documento", "ativo"])
                    docs_atualizados += 1
                    self.stdout.write(f"Documento atualizado ({rotulo}): {nome_doc}")
                continue

            novo = TiposDeDocumento.objects.create(
                tipo_pagamento=tipo,
                subtipo_pagamento=subtipo,
                tipo_documento=nome_doc,
                ativo=True,
            )
            docs_existentes.append(novo)
            docs_criados += 1
            self.stdout.write(f"Documento criado ({rotulo}): {nome_doc}")

        for nome_grupo, permissoes in GRUPOS_PERMISSOES.items():
            grupo, created = Group.objects.get_or_create(name=nome_grupo)
            if created:
                grupos_criados += 1
                self.stdout.write(f"Grupo criado: {nome_grupo}")
            else:
                grupos_atualizados += 1
                self.stdout.write(f"Grupo atualizado (reset de permissões): {nome_grupo}")

            grupo.permissions.clear()
            for permissao_str in permissoes:
                try:
                    app_label, codename = permissao_str.split(".", 1)
                except ValueError:
                    permissoes_ausentes += 1
                    self.stdout.write(self.style.WARNING(f"Permissão inválida (formato app.codename): {permissao_str}"))
                    continue

                permissao = Permission.objects.filter(
                    codename=codename,
                    content_type__app_label=app_label,
                ).first()
                if permissao is None:
                    permissoes_ausentes += 1
                    self.stdout.write(self.style.WARNING(f"Permissão ausente: {permissao_str}"))
                    continue

                grupo.permissions.add(permissao)
                permissoes_vinculadas += 1

        grupos_legados_qs = Group.objects.filter(name__in=GRUPOS_LEGADOS_SUPRIMENTOS)
        grupos_legados_removidos = grupos_legados_qs.count()
        if grupos_legados_removidos:
            grupos_legados_qs.delete()
            self.stdout.write(
                self.style.WARNING(
                    f"Grupos legados removidos: {grupos_legados_removidos}"
                )
            )

        self.stdout.write(
            self.style.SUCCESS(
                "Headstart concluído. "
                f"Formas (criadas={formas_criadas}, atualizadas={formas_atualizadas}) | "
                f"Tipos (criadas={tipos_criados}, atualizadas={tipos_atualizados}) | "
                f"Subtipos (criados={subtipos_criados}, atualizados={subtipos_atualizados}) | "
                f"Docs (criados={docs_criados}, atualizados={docs_atualizados}) | "
                f"Grupos (criados={grupos_criados}, atualizados={grupos_atualizados}, legados_removidos={grupos_legados_removidos}, "
                f"permissoes_vinculadas={permissoes_vinculadas}, permissoes_ausentes={permissoes_ausentes})"
            )
        )
