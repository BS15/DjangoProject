# Glossário do Conselho

Este glossário está organizado pela sequência lógica do workflow operacional do GeCap.

## 1. Fundamentos do processo

### Processo
Unidade administrativa e financeira central do GeCap que consolida credor, documentos, valores, status e trilha de auditoria da criação ao arquivamento.

### Credor
Pessoa física ou jurídica beneficiária do pagamento, identificada por CPF ou CNPJ, com dados bancários e de representação registrados no sistema.

### Status do Processo
Etapa em que o processo está na esteira, exibida pelo rótulo (ex.: "A PAGAR - AUTORIZADO"). Tecnicamente é o [estado](../arquitetura/glossario_workflow.md#estado) do workflow `processo_pagamento`; toda mudança passa pelo motor de workflow, que confere permissões e pré-requisitos. Diagrama: [Workflows configurados](../fluxos/workflows.md#processo_pagamento).

### Turnpike
Controle de pré-requisito que bloqueia o avanço de um processo para a próxima etapa enquanto obrigações da etapa atual (documentos, validações fiscais, autorizações) não estiverem satisfeitas. No motor de workflow, cada turnpike é uma [guarda](../arquitetura/glossario_workflow.md#guarda) declarada na transição.

### Pendência
Registro operacional de inconsistência, ausência documental ou ação obrigatória não concluída. Enquanto aberta, pode bloquear avanço de etapa e orientar atuação da fila responsável.

## 2. Pré-pagamento

### Empenho
Reserva orçamentária formal que assegura dotação para uma despesa.

### Documento Orçamentário
Documento comprobatório de lastro orçamentário usado na fase de empenho para autorizar continuidade da despesa, salvo exceções previstas para casos extraorçamentários.

### Liquidação
Etapa de conferência da despesa executada, com validação documental e fiscal.

### Nota Fiscal
Documento fiscal emitido pelo credor que formaliza a prestação de serviço ou fornecimento de bem. No GeCap, é base para cálculo de retenções e requisito documental para avanço do processo.

### Ateste de Nota Fiscal
Confirmação formal de que a nota fiscal foi validada quanto à execução do objeto e conformidade mínima. É requisito para avançar da liquidação para autorização de pagamento.

### Ordenador de Despesas
Autoridade competente para autorizar a realização de despesas e assinar documentos de empenho. No sistema, é o perfil que executa a etapa de autorização de pagamento.

## 3. Pagamento

### Lançamento Bancário
Etapa operacional em que processos autorizados são preparados e marcados como lançados para execução financeira no banco, antes do envio de comprovantes.

### Comprovante de Pagamento
Documento que comprova a execução financeira do processo, como extrato bancário, comprovante de transferência ou recibo.

## 4. Pós-pagamento

### Conferência Pós-Pagamento
Etapa de validação após o pagamento efetivo, na qual são revisados comprovantes e consistência final do processo antes da contabilização.

### Contabilização
Etapa em que a área contábil valida e aprova o registro contábil do processo pago, permitindo avanço para apreciação colegiada quando aplicável.

### Arquivamento
Encerramento administrativo final do processo após cumprimento integral das etapas e validações, preservando rastreabilidade e histórico para auditoria.

## 5. Fiscal e recolhimento

### Retenção de Imposto
Valor tributário retido sobre documento fiscal no momento da apuração da despesa, com ciclo próprio de registro, agrupamento, documentação e recolhimento.

### Processo de Recolhimento
Processo financeiro criado para consolidar retenções tributárias e viabilizar anexação de guia, comprovante e relatório mensal de recolhimento.

### Competência Fiscal
Período de referência (mês e ano) usado para organizar retenções, geração de documentos de recolhimento e integrações fiscais periódicas.

### Fonte Retentora
Entidade responsável pela retenção tributária vinculada à nota fiscal, usada para identificação, consolidação e conferência de recolhimentos.

### EFD-Reinf
Escrituração Fiscal Digital de Retenções e Outras Informações Fiscais. Obrigação acessória federal que exige transmissão periódica dos dados de retenções à Receita Federal.

## 6. Exceções e governança

### Contingência
Solicitação formal de ajuste excepcional em uma entidade já em tramitação, quando a situação original sofre alteração relevante. Passa por análise em múltiplos níveis hierárquicos antes de aplicação.

### Devolução
Registro formal de reversão de valor ou documento em um processo, usado quando há inconsistência, cobrança indevida ou necessidade de reprocessamento. Gera trilha de auditoria.

### Cancelamento
Encerramento definitivo de processo, verba indenizatória ou suprimento com justificativa obrigatória e trilha de auditoria. Quando a entidade já está em status pago ou encerrado, exige devolução correspondente na mesma transação atômica.

### Recusa
Ato formal de reprovação em etapa de aprovação (como autorização, contabilização ou conselho), com retorno controlado para status anterior e registro de motivo.

### Selagem de Domínio
Regra de imutabilidade que bloqueia alterações sensíveis em entidades já vinculadas a processos em estágios pagos ou posteriores, exceto por fluxo formal autorizado (como contingência aprovada). No motor de workflow, é declarada pela propriedade [selado](../arquitetura/glossario_workflow.md#selado) do estado.

## 7. Entidades indenizatórias e adiantamentos

### Diária
Indenização para custeio de deslocamento a serviço, com regras de concessão, autorização e comprovação.

### Reembolso
Ressarcimento de despesas realizadas pelo servidor ou membro com recursos próprios, mediante comprovação documental e autorização formal.

### Jeton
Verba indenizatória paga por participação em sessões ou reuniões, conforme norma interna.

### Auxílio
Benefício indenizatório concedido a servidores ou membros para cobertura de despesas específicas previstas em norma, sujeito a requisitos de elegibilidade e aprovação.

### Suprimento de Fundos
Adiantamento para despesas específicas e urgentes, com execução controlada e prestação de contas obrigatória.

### Prestação de Contas
Processo formal pelo qual o responsável por recursos adiantados (como no suprimento de fundos) demonstra a utilização dos valores por documentação comprobatória, dentro do prazo regulamentar.
