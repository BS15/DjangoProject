"""Consultas do suprimento de fundos às definições de workflow.

Duas definições governam o módulo (``workflows/``):

* ``suprimento_fundos`` — o suprimento (``SuprimentoDeFundos``): aberto → encerrado / cancelado;
* ``prestacao_suprimento`` — a prestação de contas (``PrestacaoContasSuprimento``):
  aberta → enviada → encerrada, com devolução para correção.

O código de ``apps/suprimentos`` pergunta à definição em vez de fixar códigos de estado: chama as
transições pela ``acao``, agrupa estados por ``etiquetas`` e acha a fila de revisão pelo painel cuja
``url`` é a tela. Renomear um estado ou acrescentar uma etapa no YAML não quebra as telas.
"""

from __future__ import annotations

from commons.workflow.consultas import (  # noqa: F401 (reexportadas para as telas do suprimento)
    acao_disponivel,
    escolhas_de_estado,
    estado_final,
    estado_inicial,
    estados_com_etiqueta,
    tem_etiqueta,
    usuario_pode,
    usuario_tem_papel_da_acao,
    vigente,
)

SUPRIMENTO_FUNDOS = "suprimento_fundos"
PRESTACAO_SUPRIMENTO = "prestacao_suprimento"

# Etiquetas de estado que o código consulta (documentadas nos YAML).
ACEITA_DESPESAS = "aceita_despesas"          # suprimento em aplicação / prestação aberta ao suprido
LIBERA_CONFERENCIA = "libera_conferencia"    # suprimento não segura mais a conferência do processo

# Ações e telas usadas pelas telas especializadas (system check avisa se faltarem na definição).
ACOES_SUPRIMENTO = {"cancelar", "encerrar"}
ACOES_PRESTACAO = {"enviar", "devolver_para_correcao", "aprovar"}
ROTA_REVISAO_PRESTACOES = "suprimentos:revisar_prestacoes_list"
