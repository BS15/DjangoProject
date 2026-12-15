# Caixa de Entrada de Demandas

A caixa de entrada é a porta do setor financeiro: todo pedido de pagamento que chega (nota com boleto,
fatura, requerimento, segunda via) entra como **demanda** antes de virar processo. É a fase A do
[Plano de Integração com o Sistema de Processos](../arquitetura/plano_integracao_sistema_processos.md):
funciona hoje com demandas registradas à mão (e-mail, protocolo em papel, balcão) e, depois da
integração, recebe as demandas do 1Doc pela mesma porta.

Fluxo: `workflows/demanda_entrada.yaml`. Código: `apps/demandas/`.

## Situações

| Situação | Significado |
|---|---|
| RECEBIDA | Registrada, ninguém assumiu ainda. |
| EM TRIAGEM | Alguém do contas a pagar assumiu. |
| REENVIADA PELO REMETENTE | Voltou corrigida depois de uma devolução. |
| DEVOLVIDA AO REMETENTE | Aguardando correção; a justificativa é o texto que o remetente recebe. |
| ACEITA | Virou processo novo ou foi juntada a um processo existente (final). |
| DESCARTADA | Duplicada, setor errado ou sem objeto, com justificativa (final). |

<!-- workflow-doc:diagrama demanda_entrada -->
```mermaid
stateDiagram-v2
    state "RECEBIDA" as recebida
    state "EM TRIAGEM" as em_triagem
    state "REENVIADA PELO REMETENTE" as reenviada
    state "DEVOLVIDA AO REMETENTE" as devolvida
    state "ACEITA" as aceita
    state "DESCARTADA" as descartada
    [*] --> recebida
    recebida --> em_triagem : Assumir a triagem
    reenviada --> em_triagem : Assumir a triagem
    recebida --> aceita : Aceitar
    em_triagem --> aceita : Aceitar
    reenviada --> aceita : Aceitar
    recebida --> devolvida : Devolver
    em_triagem --> devolvida : Devolver
    reenviada --> devolvida : Devolver
    devolvida --> reenviada : Registrar reenvio
    devolvida --> reenviada : Receber reenvio (automática)
    state "Qualquer estado não final" as origens_descartar
    origens_descartar --> descartada : Descartar
    aceita --> [*]
    descartada --> [*]
    classDef selado fill:#fff3cd,stroke:#b58900
    classDef final fill:#e9ecef,stroke:#495057,stroke-width:2px
    classDef varias_origens fill:#ffffff,stroke:#6c757d,stroke-dasharray:4 3
    class aceita,descartada final
    class origens_descartar varias_origens
```
<!-- /workflow-doc -->

Tabelas completas: [Workflows configurados](workflows.md#demanda_entrada).

## Triagem

1. **Registrar** (Caixa de Entrada → Registrar demanda): remetente, assunto, dados informados (credor,
   tipo/subtipo, nº da nota, valor, vencimento) e **todos** os arquivos recebidos. Cada arquivo recebe
   o hash SHA-256 na chegada.
2. **Organizar documentos**: ordem, tipo com que cada um entra no processo e quais serão copiados
   (desmarque versões substituídas).
3. **Aceitar**:
   - *Criar processo a partir da demanda*: abre a tela de novo processo com a capa preenchida. Ao salvar,
     a demanda é aceita **na mesma transação** e os documentos são copiados na ordem da triagem; se o
     aceite falhar, o processo não é criado.
   - *Juntar a processo existente*: copia os documentos para um processo em andamento (nota substituta,
     boleto corrigido). Processo encerrado ou com bloqueio total não recebe documentos: use contingência.
4. **Devolver** com justificativa, ou **descartar** com justificativa. Quando a correção chega,
   **Registrar correção recebida** anexa os novos arquivos à **mesma** demanda (marcados como reenvio)
   e ela volta para a caixa.

## Avisos (não bloqueiam)

Seguindo o princípio de bloquear só o ilegal ou irreversível, a triagem mostra avisos e pede
"Estou ciente" para aceitar; os avisos reconhecidos ficam gravados na trilha da transição de aceite
(`dados.avisos`), para auditoria e para o futuro painel de risco do Conselho Fiscal:

- arquivo idêntico (mesmo hash) já recebido em outra demanda;
- nota do mesmo credor e número já lançada num processo ou presente em outra demanda;
- vencimento passado (pagamento em atraso é vedado: peça novo documento ou devolva) ou próximo
  (`DEMANDAS_ALERTA_VENCIMENTO_DIAS`, padrão 5);
- credor não identificado.

## Permissões

| Permissão | Quem (padrão do `setup_headstart`) |
|---|---|
| `demandas.pode_triar_demandas` | Funcionário(a) e supervisor(a) de contas a pagar |
| `demandas.pode_visualizar_demandas` | Conselho Fiscal (consulta) |

Criar processo ou juntar documentos exige também `pagamentos.pode_editar_processos_pagamento`.

## Próximas fases

- Integração (fase D): demandas do sistema de processos chegam sozinhas (`origem = sistema_processos`,
  identificador externo único), e aceite/devolução são comunicados de volta.
- Triagem assistida por IA (fase F): `Demanda.dados_extraidos` recebe os campos lidos dos documentos,
  sempre conferidos por uma pessoa.
