# Módulo Fiscal

O módulo `fiscal` centraliza [retenções](/negocio/glossario_conselho.md#retencao-de-imposto) e obrigações acessórias do ciclo de [pagamento](/fluxos/pagamentos.md).

## Responsabilidades

- Cálculo e registro de retenções tributárias.
- Consolidação de dados fiscais por pagamento/lote.
- Preparação de informações para integrações oficiais.

!!! danger "Critical Invariant"
	- **Toda rotina fiscal DEVE usar `decimal.Decimal` para cálculos.**
	- **Qualquer inconsistência ou dado inválido (ex: EFD-Reinf) resulta em crash imediato.**
	- **Todas as mutações são protegidas por `transaction.atomic()` e `select_for_update()`.**

## Integração EFD-Reinf

- Agrupamento de eventos fiscais por prestador (R-2010 para INSS, R-4020 para IR/CSRF a pessoa jurídica).
- Geração de lotes (ZIP de XMLs) para importação em software de transmissão, que assina e envia.
- Cada evento recebe `Id` no formato do leiaute; o ambiente (`tpAmb`) vem de `REINF_TP_AMB`.
- Pagamento a pessoa física na série 4000 (R-4010) ainda não é suportado: a geração é recusada com mensagem.
- A transmissão direta ao e-CAC ainda não está habilitada.

## Relação com o fluxo

A etapa fiscal atua como gate para progressão segura até [pagamento](/fluxos/pagamentos.md) e contabilização.

Cada retenção segue o workflow `retencao_imposto` (`A RETER` → `AGRUPADA` → `RECOLHIDA`); ver
[Workflows configurados](../fluxos/workflows.md#retencao_imposto) e [Retenções](../fluxos/retencoes.md).

## Controles e validações

- Obrigatório informar [retenções](/negocio/glossario_conselho.md#retencao-de-imposto) selecionadas.
- Obrigatório anexar simultaneamente relatório de retenções, guia de recolhimento e comprovante de pagamento.
- Obrigatório informar competencia válida no campo `competencia` (normalizado internamente para `YYYY-MM-01`).
- Apenas retenções já agrupadas em [processo](/negocio/glossario_conselho.md#processo) de pagamento são elegibles para anexação.

!!! note
	Para detalhes operacionais, consulte [Dicionários Operacionais](../desenvolvedor/dicionarios_operacionais.md).
