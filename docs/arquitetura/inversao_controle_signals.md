# Inversão de Controle com Signals (histórico)

!!! warning "Padrão descontinuado em 2026-12"
    O cancelamento de verbas e suprimentos **não** usa mais o signal
    `solicitacao_cancelamento_processo`. O signal, o receiver `apps/pagamentos/receivers.py` e os
    serviços locais `apps/suprimentos/services/cancelamentos.py` e
    `apps/verbas_indenizatorias/services/cancelamentos.py` foram removidos.

## Por que foi descontinuado

O desenho previa que cada domínio satélite cancelasse a própria entidade e anunciasse o evento,
e que `pagamentos` reagisse cancelando o processo e registrando a devolução. Na prática, as duas
vias conviveram e divergiram:

- diárias, reembolsos, auxílios e o cancelamento de processo já chamavam o serviço canônico
  `apps/pagamentos/services/cancelamentos.py`;
- jetons e suprimentos seguiam pelo signal, com regras diferentes: o receiver decidia a
  devolução pelo status do **processo** (não da verba/suprimento), gravava o tipo do cancelamento
  fora do catálogo (`suprimento_fundos`, BUG-029), o status `CANCELADA - ANULADA` (inexistente)
  nos jetons e lia os campos de devolução com nomes errados (BUG-020).

Duas implementações da mesma regra de negócio é o que permitiu a divergência.

## Padrão vigente

Toda action de cancelamento chama o serviço canônico:

| Entidade | Função |
|---|---|
| Processo | `registrar_cancelamento_processo` |
| Diária, reembolso, jeton, auxílio | `cancelar_verba` |
| Suprimento de fundos | `cancelar_suprimento` |

E extrai os dados de devolução com `extrair_dados_devolucao_do_post` (implementação única em
`commons/shared/views.py`, reexportada pelo serviço). As regras estão em
[Fluxo: Cancelamento](../fluxos/cancelamento.md).

Se no futuro um novo domínio precisar de desacoplamento real, o evento deve ser emitido **pelo
serviço canônico**, depois de aplicada a regra, e nunca substituí-lo.
