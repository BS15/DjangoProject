# Trilha de Auditoria

No contexto de administração pública, o GeCap prioriza integridade histórica e prestação de contas.

## Princípios
- Não exclusão de registros de negócio críticos.
- Registro de histórico de alterações em entidades sensíveis.
- Tratamento de exceções por modelos formais (ex.: [contingência](/negocio/glossario_conselho.md#contingencia), [devolução](/negocio/glossario_conselho.md#devolucao)).

## Auditoria persistente

`django-simple-history` sustenta rastreabilidade de mudanças relevantes em dois níveis:

1. Modelos sensíveis registram histórico a cada criação, alteração ou exclusão relevante.
2. O painel de auditoria consolida históricos de múltiplos modelos em uma visão unificada, com filtros por modelo, tipo de ação, período e usuário.

Arquivos centrais:

- `apps/pagamentos/views/auditing/panels.py` — implementa `auditoria_view`, consolida históricos de modelos financeiros, fiscais e documentais.
- `apps/pagamentos/domain_models/suporte.py` — define `RegistroAcessoArquivo`, `Contingencia`, `Devolucao` e `AssinaturaAutentique` com histórico.
- Modelos críticos em múltiplos apps usam `HistoricalRecords()` em entidades como processo, retenção, documentos, suprimentos e assinatura.

## Logging técnico

Módulos sensíveis criam `logger = logging.getLogger(__name__)`. Exceções operacionais são registradas com `logger.exception(...)`. O sistema devolve feedback funcional ao usuário, mas preserva o detalhe técnico no log sem expô-lo na interface.

Principais pontos de logging:

- `commons/shared/storage_utils.py`
- `apps/verbas_indenizatorias/views/shared/documents.py`
- `apps/pagamentos/views/support/sync/pagamentos.py`
- `apps/pagamentos/views/support/signatures.py`
- `apps/verbas_indenizatorias/services/processo_integration.py`

O estado do processo só muda pelo motor de workflow (`processo.transicionar(<transição>, usuario)`). O motor recusa mudanças diretas: `save()` não altera `estado` fora de uma transição e `update(estado=...)` é bloqueado. Cada transição grava um `TransicaoRegistro` com o usuário, o papel, a origem, o destino e a justificativa, e o histórico (`simple_history`) atribui a mudança ao mesmo usuário. Assim, cada transição fica rastreada até o operador que a executou.

## Valor para compliance
- Evidência temporal de decisão e execução.
- Transparência em divergências e correções.
- Redução de risco regulatório e operacional.
