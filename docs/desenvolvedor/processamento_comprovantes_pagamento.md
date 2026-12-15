# Processamento e Vinculação de Comprovantes de Pagamento

Esta página detalha o funcionamento técnico da etapa **"Baixa em Lote de Comprovantes"**: como o PDF de comprovantes emitido pelo banco é fatiado, como os dados de cada comprovante são extraídos, quais critérios sugerem o credor e como cada comprovante é efetivamente vinculado ao processo de pagamento.

!!! info "Escopo"
    O resumo operacional da etapa está em [Fluxo de Pagamentos — seção 13](../fluxos/pagamentos.md#13-upload-de-comprovantes) e no [Guia do operador — seção 3.8](../fluxos/pagamentos_operador_contas_pagar.md#38-upload-e-vinculo-de-comprovantes). Esta página é a referência de implementação.

!!! info "Estado atual"
    A etapa funciona de ponta a ponta: rotas registradas, vinculação gravando o comprovante e o turnpike respondendo em JSON. Os defeitos da etapa estão listados na [seção 10](#10-defeitos-conhecidos-e-pontos-de-evolucao). Esta página descreve o comportamento **implementado**, apontando onde ele diverge do esperado.

## 1. Visão geral

| Item | Valor |
|---|---|
| Etapa da esteira | `LANÇADO - AGUARDANDO COMPROVANTE` → `PAGO - EM CONFERÊNCIA` |
| Permissão | `pagamentos.operador_contas_a_pagar` (todas as views) |
| Código | `apps/pagamentos/views/payment/comprovantes/` |
| Template | `apps/retencoes/templates/fiscal/painel_comprovantes.html` (fica em `retencoes`, mas pertence à etapa de `pagamentos` — dívida técnica) |
| Utilitários | `commons/shared/pdf_tools.py` (`split_pdf_to_temp_pages`), `commons/shared/text_tools.py` (`normalize_account`) |
| Bibliotecas | `pypdf` (fatiamento), `pdfplumber` (extração de texto) |
| Modelos gravados | `DocumentoProcesso`, `ComprovantePagamento` (alias legado `ComprovanteDePagamento`) |

| Arquivo | Responsabilidade |
|---|---|
| `panels.py` | `painel_comprovantes_view` — GET; lista processos aguardando comprovante |
| `apis.py` | `api_fatiar_comprovantes` — POST multipart; fatia o PDF e devolve os dados extraídos |
| `helpers.py` | `processar_pdf_comprovantes` — extração de texto, campos e sugestão de credor |
| `actions.py` | `vincular_comprovantes_action` (exposta também como `api_vincular_comprovantes`) — POST JSON; grava e avança o status |

**Rotas** (`apps/pagamentos/urls.py`, todas com `pagamentos.operador_contas_a_pagar`):

| Nome | Método e URL | View |
|---|---|---|
| `pagamentos:painel_comprovantes` | GET `/processos/comprovantes/` | `painel_comprovantes_view` |
| `pagamentos:api_fatiar_comprovantes` | POST `/api/comprovantes/fatiar/` | `api_fatiar_comprovantes` |
| `pagamentos:api_vincular_comprovantes` | POST `/api/comprovantes/vincular/` | `vincular_comprovantes_action` |

O botão "Baixa em Lote de Comprovantes" de `pagamentos/contas_a_pagar.html` abre `painel_comprovantes`.

## 2. Fluxo ponta a ponta

```mermaid
sequenceDiagram
    autonumber
    actor Op as Operador
    participant UI as painel_comprovantes.html
    participant P as painel_comprovantes_view
    participant F as api_fatiar_comprovantes
    participant H as processar_pdf_comprovantes
    participant S as default_storage (temp/)
    participant V as vincular_comprovantes_action
    participant DB as Banco de dados

    Op->>P: GET painel
    P->>DB: Processos em LANÇADO - AGUARDANDO COMPROVANTE
    P-->>UI: processos_json (id, credor, valor_liquido, empenho)
    Op->>UI: Envia PDF do banco + modo (auto/manual)
    UI->>F: POST multipart (pdf_banco, modo)
    alt modo = manual
        F->>S: split_pdf_to_temp_pages
    else modo ≠ manual (auto)
        F->>H: processar_pdf_comprovantes
        H->>S: split_pdf_to_temp_pages
        loop cada página
            H->>H: pdfplumber extrai texto, regex extrai campos
            H->>DB: busca Credor (CPF/CNPJ) e ContasBancarias (agência/conta)
        end
    end
    F-->>UI: lista de comprovantes (temp_path, url, página, dados extraídos)
    Op->>UI: Revisa/edita credor, valor, data e seleciona comprovantes
    UI->>UI: Destaca processos cujo valor líquido = soma selecionada
    Op->>UI: Clica no processo e confirma
    UI->>V: POST JSON {processo_id, comprovantes[]}
    V->>DB: checa status (fora da transação)
    V->>DB: transaction.atomic: cria documentos, data_pagamento, transição registrar_comprovante (guardas + efeitos), competências
    V->>S: remove arquivos temporários usados
    V-->>UI: sucesso → remove comprovantes e processo das listas
```

## 3. Painel (`painel_comprovantes_view`)

- Consulta os processos dos estados do painel ligado à rota `pagamentos:painel_comprovantes` (`filtro_da_rota`; no fluxo padrão, `LANÇADO - AGUARDANDO COMPROVANTE`), ordenados por `credor__nome` e `id`.
- Serializa para o template apenas `id`, `credor_nome` (`"Sem Credor"` se ausente), `valor_liquido` (string, `"0.00"` se nulo) e `n_nota_empenho` (`"S/N"` se nulo).
- A tela tem três áreas: upload/lista de comprovantes, pré-visualização do PDF (iframe que só carrega URLs da mesma origem) e lista de processos pendentes com filtro por credor ou empenho.

!!! note "Pré-visualização"
    A pré-visualização e o botão "Abrir PDF" usam a `url` devolvida pelo fatiamento, que aponta para `comprovante_temporario_view` (`/pagamentos/api/comprovantes/temporario/<nome>/`). A view exige `pagamentos.operador_contas_a_pagar`, só aceita nomes no formato `temp_comprovante_*.pdf` e entrega o arquivo via `X-Accel-Redirect`, pois `location /media/` é `internal` no nginx.

## 4. Fatiamento do PDF (`api_fatiar_comprovantes`)

Entrada: `multipart/form-data` com `pdf_banco` (arquivo) e `modo`. Somente o valor exato `manual` ativa o modo manual; **qualquer outro valor, ou a ausência do campo, é tratado como `auto`**.

Antes de processar, `validar_pdf_banco` recusa (resposta `{"sucesso": false, "erro": …}`) o arquivo que:

- excede `settings.COMPROVANTES_MAX_BYTES` (padrão 20 MB);
- não é PDF pela assinatura (magic bytes), qualquer que seja a extensão;
- não pode ser lido pelo `pypdf`;
- tem mais páginas que `settings.COMPROVANTES_MAX_PAGINAS` (padrão 200).

### 4.1 `split_pdf_to_temp_pages`

1. Lê o PDF com `pypdf.PdfReader`.
2. Para **cada página**, cria um `PdfWriter` com aquela página única — premissa: **uma página = um comprovante**.
3. Salva em `default_storage` no caminho `temp/temp_comprovante_<uuid8>_pag<N>.pdf`.
4. Devolve, por página: `temp_path`, `url` (rota autenticada `pagamentos:comprovante_temporario_detail`, seção 3) e `pagina` (1-based).

### 4.2 Modos

| Modo | Comportamento | Campos devolvidos |
|---|---|---|
| `manual` | Apenas fatia | `temp_path`, `url`, `pagina` — o operador preenche credor, valor e data |
| `auto` (padrão) | Fatia e roda `processar_pdf_comprovantes` | os anteriores + `credor_extraido`, `valor_extraido`, `data_pagamento`, `numero_comprovante`, `cpf_cnpj_encontrados`, `contas_encontradas` |

`serializar_comprovante` substitui os objetos `Credor` das listas `cpf_cnpj_encontrados`/`contas_encontradas` pelo nome do credor (ou `null`), tornando a resposta serializável.

Resposta: `{"sucesso": true, "comprovantes": [...], "modo": "<modo>"}`. Erros de leitura (`PdfReadError`, `OSError`, `TypeError`, `ValueError`) retornam `{"sucesso": false, "erro": "..."}`; sem arquivo, `"Arquivo não enviado."`.

## 5. Extração de dados (modo `auto`)

Para cada página temporária, `processar_pdf_comprovantes`:

1. Abre o arquivo com `pdfplumber` e extrai o texto da página (`extract_text()`; vazio se não houver camada de texto — PDFs escaneados não são suportados, não há OCR).
2. Colapsa todo espaço em branco em um único espaço (`texto_flat`).
3. Aplica `_extract_comprovante_fields` (regras abaixo).
4. Tenta identificar o credor (seção 6).

### 5.1 Regras de extração (`_extract_comprovante_fields`)

| Campo | Padrão (regex) | Regra / tratamento |
|---|---|---|
| `valor_extraido` | `VALOR TOTAL`, `VALOR DO DOCUMENTO`, `VALOR COBRADO`, `VALOR EM DINHEIRO` ou `VALOR`, seguido de `:` e `R$` opcionais e de `[\d.,]+` (case-insensitive) | Usa a **primeira** ocorrência no texto que seja conversível (a ordem das alternativas não dá prioridade a `VALOR TOTAL`). Formato brasileiro: remove `.` e troca `,` por `.`. Sem ocorrência válida → `0.00` |
| `cpf_cnpj` | `\d{2}.\d{3}.\d{3}/\d{4}-\d{2}` ou `\d{3}.\d{3}.\d{3}-\d{2}` | Todas as ocorrências; exige a **máscara formatada** |
| `contas` | `AG[EÊ]NCIA\s*:?\s*([\dXx-]+)\s*CONTA\s*:?\s*([\d.-]+[Xx]?)` (case-insensitive) | Todas as ocorrências; aceita `AGENCIA`, `Agência` etc., `:` opcional e dígito verificador `X` na agência e na conta |
| `data_pagamento` | `DATA`, `DATA DO PAGAMENTO`, `DATA DA TRANSFERENCIA` ou `DEBITO EM`, seguido de `:` opcional e de `dd/mm/aaaa` (case-insensitive) | Primeira ocorrência, convertida para ISO `aaaa-mm-dd`; ausente → `""` |
| `numero_comprovante` | `NR.AUTENTICACAO` + código **alfanumérico** no formato `X.XXX.XXX.XXX.XXX.XXX` (case-insensitive) | Ausente → `""` |

!!! note "Leiaute bancário"
    Os padrões foram escritos para o leiaute de comprovantes do banco usado pelo órgão (rótulos em maiúsculas e sem acento). Comprovantes de outro leiaute tendem a vir com valor `0.00` e sem credor, exigindo preenchimento manual. Como a busca de valor e de data pega a primeira ocorrência, um rótulo genérico (`VALOR`, `DATA`) anterior ao campo desejado pode ser capturado no lugar dele — por isso a revisão do operador é obrigatória.

## 6. Sugestão de credor

A identificação do credor é **apenas uma sugestão** exibida na coluna "Credor"; ela **não** escolhe o processo. Usa as configurações do órgão pagador para descartar os dados do próprio órgão, que também aparecem no comprovante:

| Setting (`.env`) | Uso |
|---|---|
| `ORGAO_CNPJ` | CNPJ do órgão, ignorado na busca por CPF/CNPJ |
| `ORGAO_BANCO_AGENCIA` / `ORGAO_BANCO_CONTA` | Conta de débito do órgão, ignorada na busca por conta |

Se qualquer uma estiver vazia, é registrado um `warning` e a reconciliação perde precisão (o órgão pode ser sugerido como credor).

```mermaid
flowchart TD
    A[Texto da página] --> B[CPF/CNPJ extraídos]
    A --> C[Pares agência/conta extraídos]
    B --> D{Somente dígitos = ORGAO_CNPJ?}
    D -- sim --> X[Descarta]
    D -- não --> E["Credor.filter(cpf_cnpj=valor formatado).first()"]
    C --> F{"Agência E conta normalizadas = conta do órgão?"}
    F -- sim --> X
    F -- não --> G["ContasBancarias.filter(agencia=bruta, conta=normalizada).first() → titular"]
    E --> H{Credor por CPF/CNPJ?}
    H -- sim --> R[credor_extraido = credor.nome]
    H -- não --> I{Titular por conta?}
    G --> I
    I -- sim --> R
    I -- não --> N[credor_extraido = null]
```

Detalhes:

- **Prioridade:** CPF/CNPJ vence conta bancária; em cada critério vale o **primeiro** registro encontrado.
- **CPF/CNPJ:** comparado por dígitos. Como o cadastro aceita CPF/CNPJ com ou sem máscara, a consulta a `Credor.cpf_cnpj` procura as duas formas (só dígitos e mascarada).
- **Conta:** agência e conta são comparadas por uma chave só com dígitos e `X` (maiúsculo), calculada dos dois lados — no extraído em Python (`_chave_bancaria`) e no cadastro por expressão SQL (`_chave_bancaria_db`, que remove `-`, `.`, espaço e `/`). Assim `1234-5 / 98765-0` casa com `12345 / 987650`. A exclusão da conta do órgão continua usando `normalize_account`.
- Todos os candidatos (encontrados ou não) são devolvidos em `cpf_cnpj_encontrados` e `contas_encontradas`, para diagnóstico.

## 7. Seleção e validação no front-end

Toda a associação comprovante ↔ processo é feita no navegador (`painel_comprovantes.html`):

1. Os comprovantes ficam em memória (`comprovantesEmMemoria`), com filtros e ordenação por página, credor, valor e data.
2. Credor, valor e data de cada linha são campos editáveis. Cada edição é gravada imediatamente em `comprovantesEmMemoria`, que é a única fonte de verdade: filtros e ordenação redesenham a tabela a partir dela sem perder o que o operador digitou, e soma e payload também são calculados dela — nunca do DOM.
3. O operador marca um ou mais comprovantes. A soma dos valores selecionados é recalculada a cada marcação e a cada edição de valor, inclusive para comprovantes selecionados que estejam ocultos por filtro.
4. Processos cujo `valor_liquido` confere com a soma recebem destaque (`selecionavel-ativo`) — é esse o **critério de associação**: valor, não credor.
5. Ao clicar num processo, `solicitarVinculo` bloqueia a operação se não houver comprovantes carregados/selecionados ou se a soma não conferir, mostrando a diferença. Destaque e bloqueio usam a mesma função, `valoresConferem`: diferença de até R$ 0,01, comparada em centavos — o mesmo critério do turnpike (seção 8).
6. Após confirmação, envia `POST` JSON:

```json
{
  "processo_id": 123,
  "comprovantes": [
    {"temp_path": "temp/temp_comprovante_ab12cd34_pag1.pdf", "valor_pago": 1500.0,
     "credor_nome": "FORNECEDOR X", "data_pagamento": "2026-11-28",
     "numero_comprovante": "A.B1C.2D3.E4F.5G6.H7I"}
  ]
}
```

Vários comprovantes podem compor um único processo (pagamento parcelado em mais de uma transação). Em caso de sucesso, os comprovantes usados e o processo saem das listas, sem recarregar a página. A action responde sempre JSON (inclusive para processo inexistente e recusa do turnpike); um 403 ou 500 é informado como tal ao operador, sem a mensagem genérica de "Erro de conexão".

!!! note "Número do comprovante"
    `numero_comprovante` é extraído no modo `auto` e enviado no payload; no modo `manual` vai vazio e é gravado como `NULL`.

!!! note "`temp_path` controlado pelo cliente"
    A action só aceita caminhos no formato gerado pelo fatiamento (`temp/temp_comprovante_*.pdf`); qualquer outro caminho do storage é recusado antes de qualquer gravação.

## 8. Vinculação (`vincular_comprovantes_action`)

### 8.1 Validações prévias

| Condição | Resposta |
|---|---|
| `processo_id` ausente | `"ID do processo não informado."` |
| `comprovantes` vazio | `"Nenhum comprovante enviado."` |
| Processo inexistente | `"Processo #N não encontrado."` |
| Status ≠ `LANÇADO - AGUARDANDO COMPROVANTE` | `"Processo #N não está no status correto..."` |
| Corpo não-JSON | `"JSON inválido no corpo da requisição."` |
| `temp_path` fora de `temp/temp_comprovante_*.pdf` | `"Arquivo de comprovante inválido: …"` |
| Arquivo temporário inexistente | `"Arquivo de comprovante não encontrado (reenvie o PDF do banco): …"` |

Os itens são todos validados antes de qualquer gravação: nenhum comprovante confirmado é descartado em silêncio.

O status é checado de novo **dentro** da transação, com o processo travado (`select_for_update`): de duas submissões simultâneas para o mesmo processo, a segunda recebe `"Processo #N já foi baixado ou mudou de status..."` e nada grava.

### 8.2 Gravação

1. Obtém (ou cria) o `TiposDeDocumento` **"Comprovante de Pagamento"** — ainda fora da transação.
2. Abre `transaction.atomic`, trava o processo e revalida o status (8.1); depois, para cada comprovante:
    - lê o arquivo indicado por `temp_path` (já validado);
    - cria `DocumentoProcesso` (`tipo` = Comprovante de Pagamento, `ordem=99`, arquivo `Comprovante_Proc_<id>_<n>.pdf`);
    - cria `ComprovantePagamento` (`tipo` = Comprovante de Pagamento) com `credor_nome`, `valor_pago`, `data_pagamento`, `numero_comprovante` e cópia do mesmo arquivo.
3. Se algum comprovante trouxe data, a **primeira data não vazia** vira `processo.data_pagamento` e as retenções das notas cujo código tem `regra_competencia = "pagamento"` são re-salvas (o `save()` de `RetencaoImposto` recalcula `competencia` pela `data_pagamento` da própria retenção ou, na falta dela, pela do processo). Isso acontece **antes** da transição, porque depois dela o processo fica selado (pós-pagamento).
4. `processo.transicionar("registrar_comprovante", request.user)`, que:
    - executa o papel e as guardas da transição (seção 8.3); se algo for recusado, lança `TransicaoBloqueada` (um `ValidationError`), a action devolve `{"sucesso": false, "erro": <mensagens>}` e a transação inteira é desfeita;
    - grava o estado `pago_em_conferencia` e o `TransicaoRegistro` (histórico atribuído ao usuário);
    - executa o efeito `integrar_dominios_vinculados`, que chama `gerar_documentos_relacionados_por_transicao` e `sincronizar_relacoes_apos_transicao`. Ao entrar em `PAGO`, os hooks de `verbas_indenizatorias` **geram os anexos** de cada verba vinculada (PCD de diárias, requerimento de reembolso de combustível, recibos de jeton e de auxílio-representação) e **marcam essas verbas como `PAGA`**. Os hooks de `suprimentos` são neutros nessa transição.

Depois do commit, os arquivos temporários usados são removidos (falhas só geram `warning`). Cada vinculação registra `mutation=vincular_comprovantes` no log e o histórico (`simple_history`) atribui a mudança de status ao usuário.

### 8.3 Guardas da transição `registrar_comprovante` (`LANÇADO - AGUARDANDO COMPROVANTE → PAGO - EM CONFERÊNCIA`)

Declaradas em `workflows/processo_pagamento.yaml` e implementadas em `apps/pagamentos/workflow_regras.py`. Repetem no servidor a validação do front-end:

- `exige_documento_do_tipo`: precisa existir ao menos um `DocumentoProcesso` do tipo "COMPROVANTE DE PAGAMENTO" (garantido pelo passo 2 quando ao menos um arquivo foi gravado);
- `comprovantes_somam_valor_liquido` (com `exceto_se: campo_contem` quando o nome do tipo de pagamento contém **SUPRIMENTO**): a soma de `ComprovantePagamento.valor_pago` do processo deve igualar o `valor_liquido` com tolerância de R$ 0,01 — a soma considera **todos** os comprovantes já ligados ao processo;
- `recolhimentos_impostos_completos`: quando o nome do tipo de pagamento contém **IMPOSTO**, todas as retenções precisam estar com documentação completa (`validar_completude_recolhimento_impostos`; ver [BUG-015](../qualidade/bugs_conhecidos.md#bug-015)).

Se uma guarda falhar, `TransicaoBloqueada` desfaz a transação inteira (nenhum documento fica gravado e os temporários são preservados).

## 9. Ciclo de vida dos arquivos temporários

- São criados em `temp/` a cada fatiamento (nos dois modos).
- Só são removidos quando usados numa vinculação bem-sucedida.
- Páginas não vinculadas, ou PDFs fatiados e abandonados, são removidos pelo comando `python manage.py limpar_comprovantes_temporarios` (padrão: arquivos com mais de 24 horas; `--horas N`, `--dry-run`). Esses arquivos contêm dados bancários e CPF/CNPJ de terceiros, por isso o comando deve ser agendado (ver [Deploy](../operacoes/deploy.md#limpeza-de-comprovantes-temporarios)).
- São entregues apenas pela view autenticada da seção 3, nunca por URL direta de `/media/`.
- O conteúdo vinculado é persistido duas vezes (no `DocumentoProcesso` e no `ComprovantePagamento`).

## 10. Defeitos conhecidos e pontos de evolução

Não há defeitos abertos neste fluxo. Os já corrigidos (BUG-001, 009, 010, 032, 033, 034, 035, 036, 037, 038, 039, 040, 041 e 042) têm testes de regressão em `tests/fluxos/test_comprovantes_pagamento.py`, `tests/fluxos/test_limpeza_comprovantes_temporarios.py` e `tests/fluxos/test_pagamentos_fluxo_feliz.py`. Os do JavaScript do painel (BUG-033, 039 e 042) são cobertos por testes de navegador em `tests/e2e/test_painel_comprovantes.py`.

Pontos de evolução que não são defeitos:

- Avaliar suporte a comprovantes com mais de uma página ou mais de um comprovante por página.
- Mover o template para `apps/pagamentos/templates/`.
- Persistir o arquivo uma única vez (hoje duplicado em `DocumentoProcesso` e `ComprovantePagamento`).
- Remover os imports sem uso de `apis.py` (`json`, `ValidationError`, `transaction`, `ContentFile`, `default_storage`, `get_object_or_404` e os modelos).

## Referências

- [Inventário de Actions — Pagamentos / Payment](inventario_actions_pagamentos_payment.md#namespace-paymentcomprovantes)
- [Fluxo de Pagamentos](../fluxos/pagamentos.md)
- [Retenções](../fluxos/retencoes.md)
- [Gestão de Documentos e Armazenamento](../arquitetura/gestao_documentos_armazenamento.md)
- [Registro de Defeitos Conhecidos](../qualidade/bugs_conhecidos.md)
