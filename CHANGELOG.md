# Changelog

Todas as mudanças notáveis neste projeto são documentadas aqui.

O formato segue [Keep a Changelog](https://keepachangelog.com/pt-BR/1.0.0/) e o projeto adota [Versionamento Semântico](https://semver.org/lang/pt-BR/).

> **Nota — Clean Slate Protocol (Pré-V1):** Durante a fase pré-V1, mudanças de schema incompatíveis são resolvidas com reinicialização do banco de dados ao invés de migrações complexas de dados. Alterações de schema quebradas são registradas aqui com a indicação `[CLEAN SLATE]` ao invés de notas de migração.

---

## [Não Lançado]

_Mudanças em desenvolvimento ativo que ainda não foram versionadas._

### Adicionado
- Workflow fase 5: pendências (`workflows/pendencia.yaml`) e contingências (`workflows/contingencia.yaml`)
  no motor. A contingência passa de novo por todas as instâncias que o registro já passou (supervisão,
  ordenador, contador, conselho), em ordem, e aplica a correção ao fim da cadeia; um painel único para
  processo e diária. Liberação de edição do processo só depois de aprovada, até ser encerrada.
  Segregação solicitante ≠ aprovador por `CONTINGENCIA_APROVADOR_DIFERENTE_DO_SOLICITANTE` (CRECI-SC: ligada).
  **[CLEAN SLATE]** contingências antigas são descartadas na migração; `ContingenciaDiaria` e
  `StatusOpcoesPendencia` removidos; `CancelamentoProcessual` passa a ter alvo genérico.
- Documentação gerada dos workflows: `python manage.py workflow_documentar` escreve, a partir dos YAML e
  dos overlays, o diagrama de estados (Mermaid) e as tabelas de estados, transições, papéis, painéis e
  diferenças por instalação nos trechos marcados de `docs/`; nova página `docs/fluxos/workflows.md` com
  todos os workflows e o catálogo de blocos. `--verificar` (CI) e `commons/workflow/tests/test_documentacao.py`
  falham quando a documentação fica desatualizada.
- Subtipos de pagamento (`SubtiposPagamento`): o processo pode ter um subtipo opcional, coerente com o seu
  tipo, e cada subtipo pode ter documentos próprios. A capa oferece só os subtipos do tipo escolhido, e o
  hub de documentos passa a oferecer os documentos gerais, os do tipo e os do subtipo. O `setup_headstart`
  semeia os subtipos do plano de classificação documental (folha, encargos, repasses, consignações,
  sentenças, custas e tarifas, e IMPOSTOS: TRIBUTOS FEDERAIS, INSS DE TERCEIROS e ISS por prefeitura).
- Código de imposto pode indicar o subtipo de IMPOSTOS do seu recolhimento ; o agrupamento de retenções preenche o
  subtipo do processo a partir dele. Códigos da EFD-Reinf sem subtipo seguem a série (S2000 → INSS DE
  TERCEIROS, S4000 → TRIBUTOS FEDERAIS).
- `setup_headstart` semeia oito tipos de pagamento novos, seguindo o plano de classificação documental de
  contas a pagar de um conselho profissional: COMPRAS EVENTUAIS, ENCARGOS DA FOLHA, REPASSES, RESTITUIÇÕES,
  CONSIGNAÇÕES, CAUÇÕES E GARANTIAS, SENTENÇAS JUDICIAIS e CUSTAS E TARIFAS, cada um com sua lista de
  documentos. REMUNERAÇÃO também passa a ter documentos.

### Alterado
- Overlay CRECI-SC: `A PAGAR - AGUARDANDO 2ª ASSINATURA` passa a ser origem também de
  `cancelar_por_vinculo` (antes só de `cancelar`). Rótulos acentuados nas transições do processo de
  pagamento (`Lançar`, `Enviar para autorização`...).
- Documentação de workflow atualizada para o motor: diagramas desenhados à mão substituídos pelos
  gerados, guia do motor com os componentes, glossário com etiqueta, ação, estado de entrada,
  transição automática, painel e regra ligada por configuração; removidas referências a status
  antigos (`status_choice`, `opcao_status`, `definir_status`).
- DOCUMENTOS ORÇAMENTÁRIOS, NOTA FISCAL (NF) e COMPROVANTE DE PAGAMENTO passam a ser documentos gerais (sem
  tipo de pagamento), pois o código os busca pelo nome sem filtrar o tipo. Antes os dois primeiros ficavam
  presos a CONTAS FIXAS. Duplicatas antigas desses nomes são removidas pelo `setup_headstart`.

### Corrigido
- Diárias: o vínculo a processo existente aceitava qualquer processo em pré-autorização, inclusive de contas
  fixas ou com notas fiscais, sobrescrevendo valor e tipo de pagamento do processo. Agora só processos de
  VERBAS INDENIZATÓRIAS sem pagamentos de outra natureza são aceitos.
- Hub e itens do processo de verbas mostravam só um tipo de verba; agora mostram todos os tipos presentes.
- A capa geral de pagamentos permitia mudar um processo de contas para VERBAS INDENIZATÓRIAS; o tipo agora é
  reservado ao agrupamento de verbas, como SUPRIMENTO DE FUNDOS já era aos suprimentos.
- O editor de processos de verbas abria qualquer processo pelo ID e, ao salvar, forçava tipo VERBAS e valor
  igual à soma das verbas (zerando um processo de contas). Agora responde 404 a processos de outro tipo.

### Adicionado
- `VERBAS_PERMITIR_TIPOS_MISTOS_NO_PROCESSO` (padrão `False`): permite agrupar tipos diferentes de verba no
  mesmo processo.

---

## [0.1.0-alpha] — Pré-V1

Estado atual do sistema ao final da fase de bootstrapping.

### Adicionado

#### Domínio Pagamentos
- Esteira completa de processos financeiros: A EMPENHAR → AGUARDANDO LIQUIDAÇÃO → EM LIQUIDAÇÃO → AGUARDANDO PAGAMENTO → PAGO → PAGO - EM CONFERÊNCIA → CONTABILIZADO → ARQUIVADO.
- Cadastro e edição de processos com Nota Fiscal, retenções de impostos e documentos anexos.
- Devoluções processuais e Contingências com fluxo de aprovação hierárquica.
- Integração com SISCAC para conciliação de número serial de processos.
- Integração com API Autentique para assinatura digital de documentos.
- Painel de Contas a Pagar com empenho, autorização e lançamento bancário.
- Painel de Conferência e Contabilização pós-pagamento.

#### Domínio Verbas Indenizatórias
- Diárias: ciclo RASCUNHO → SOLICITADA → APROVADA, com agrupamento em processo de pagamento.
- Reembolsos, Auxílios e Jetons com fluxo de autorização e agrupamento.
- Revisão por operador de contas a pagar antes do agrupamento (status REVISADA obrigatório).

#### Domínio Suprimentos de Fundos
- Criação de suprimento com geração automática de Processo em A EMPENHAR.
- Registro de despesas pelo suprido.
- Prestação de Contas formal: ABERTA → ENVIADA → ENCERRADA.
- Devolução automática do saldo remanescente ao fechar a prestação.

#### Domínio Fiscal
- Painel de retenções de impostos com agrupamento em Processo IMPOSTOS.
- Anexação de guias e comprovantes por competência.
- Geração e transmissão de lotes EFD-Reinf.

#### Domínio Credores
- Cadastro e manutenção de credores com dados bancários.

#### Infraestrutura
- RBAC por domínio via `@permission_required` com `raise_exception=True`.
- `GlobalLoginRequiredMiddleware` protegendo todas as rotas.
- Validação de uploads por magic bytes (PDF, JPEG, PNG).
- Trilha de auditoria imutável via `django-simple-history`.
- Wiki MkDocs Material publicada com arquitetura, fluxos, RBAC e referência de API.
- Documentação de operações: deploy, backup/restore, monitoramento e troubleshooting.
