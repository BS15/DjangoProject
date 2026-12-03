# Processamento e Vinculação de Comprovantes de Pagamento

Esta página detalha o funcionamento técnico da etapa **"Baixa em Lote de Comprovantes"**: como o PDF de comprovantes emitido pelo banco é fatiado, como os dados de cada comprovante são extraídos, quais critérios sugerem o credor e como cada comprovante é efetivamente vinculado ao processo de pagamento.

!!! info "Escopo"
    O resumo operacional da etapa está em [Fluxo de Pagamentos — seção 13](../fluxos/pagamentos.md#13-upload-de-comprovantes) e no [Guia do operador — seção 3.8](../fluxos/pagamentos_operador_contas_pagar.md#38-upload-e-vinculo-de-comprovantes). Esta página é a referência de implementação.

!!! danger "Estado atual: etapa inoperante"
    No código atual a etapa **não funciona de ponta a ponta**: as rotas não estão registradas ([BUG-010](../qualidade/bugs_conhecidos.md#bug-010)) e, mesmo chamada diretamente, a vinculação falha com `IntegrityError` ([BUG-009](../qualidade/bugs_conhecidos.md#bug-009)). Os demais defeitos da etapa estão listados na [seção 10](#10-defeitos-conhecidos-e-pontos-de-evolucao). Esta página descreve o comportamento **implementado**, apontando onde ele diverge do esperado.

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

!!! warning "Roteamento — BUG-010"
    O template referencia as URLs nomeadas `painel_comprovantes`, `api_fatiar_comprovantes` e `api_vincular_comprovantes` (também usadas no botão "Baixa em Lote de Comprovantes" de `pagamentos/contas_a_pagar.html`). Essas rotas existiam apenas em `DjangoProject/urlconf/core.py` (`processos/comprovantes/`, `api/comprovantes/fatiar/`, `api/comprovantes/vincular/`), removido no commit `ddd5159` por ser código sem consumidores. No estado atual do repositório **nenhum `urls.py` ativo registra essas três views**, de modo que o `{% url %}` do template não resolve. O defeito está catalogado como [BUG-010](../qualidade/bugs_conhecidos.md#bug-010) (rotas ausentes) e [BUG-001](../qualidade/bugs_conhecidos.md#bug-001) (nomes de URL inexistentes). Ao restabelecer as rotas, registrá-las em `apps/pagamentos/urls.py` com os mesmos nomes.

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
    V->>DB: transaction.atomic: cria documentos, avança status (turnpike + hooks), data_pagamento, competências
    V->>S: remove arquivos temporários usados
    V-->>UI: sucesso → remove comprovantes e processo das listas
```

## 3. Painel (`painel_comprovantes_view`)

- Consulta `Processo` com `status__opcao_status__iexact = LANÇADO - AGUARDANDO COMPROVANTE`, ordenado por `credor__nome` e `id`.
- Serializa para o template apenas `id`, `credor_nome` (`"Sem Credor"` se ausente), `valor_liquido` (string, `"0.00"` se nulo) e `n_nota_empenho` (`"S/N"` se nulo).
- A tela tem três áreas: upload/lista de comprovantes, pré-visualização do PDF (iframe que só carrega URLs da mesma origem) e lista de processos pendentes com filtro por credor ou empenho.

!!! warning "Pré-visualização em produção — BUG-036"
    A pré-visualização e o botão "Abrir PDF" usam a `url` devolvida pelo fatiamento (`/media/temp/...`). Em `nginx/nginx.conf`, `location /media/` é `internal` (só serve respostas com `X-Accel-Redirect`), portanto essas URLs respondem 404 atrás do nginx. Ver [BUG-036](../qualidade/bugs_conhecidos.md#bug-036).

## 4. Fatiamento do PDF (`api_fatiar_comprovantes`)

Entrada: `multipart/form-data` com `pdf_banco` (arquivo) e `modo`. Somente o valor exato `manual` ativa o modo manual; **qualquer outro valor, ou a ausência do campo, é tratado como `auto`**.

Não há validação de tamanho, de assinatura do arquivo nem de número de páginas antes do processamento ([BUG-041](../qualidade/bugs_conhecidos.md#bug-041)); um arquivo que não seja PDF só é recusado quando o `pypdf` falha ao lê-lo.

### 4.1 `split_pdf_to_temp_pages`

1. Lê o PDF com `pypdf.PdfReader`.
2. Para **cada página**, cria um `PdfWriter` com aquela página única — premissa: **uma página = um comprovante**.
3. Salva em `default_storage` no caminho `temp/temp_comprovante_<uuid8>_pag<N>.pdf`.
4. Devolve, por página: `temp_path`, `url` (`default_storage.url`, ver BUG-036) e `pagina` (1-based).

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
| `contas` | `AGENCIA:\s*([\d-]+)\s*CONTA:\s*([\d.-]+[Xx]?)` | Todas as ocorrências; **case-sensitive** e sem acento (`AGÊNCIA` e `Agencia` não casam); a agência **não aceita dígito `X`** — só a conta aceita ([BUG-038](../qualidade/bugs_conhecidos.md#bug-038)) |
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
- **CPF/CNPJ:** a comparação com o órgão usa apenas dígitos, mas a consulta a `Credor.cpf_cnpj` usa o valor **com máscara**, como aparece no PDF. O cadastro aceita CPF/CNPJ com ou sem máscara, então credores cadastrados só com dígitos não são encontrados ([BUG-038](../qualidade/bugs_conhecidos.md#bug-038)).
- **Conta:** `normalize_account` remove espaços (e pontos da conta) e converte para maiúsculas; hífens são mantidos. A consulta a `ContasBancarias` usa a agência **bruta** e a conta **normalizada**, então divergências de formato com o cadastro (hífen, ponto, dígito verificador) impedem o casamento.
- Todos os candidatos (encontrados ou não) são devolvidos em `cpf_cnpj_encontrados` e `contas_encontradas`, para diagnóstico.

## 7. Seleção e validação no front-end

Toda a associação comprovante ↔ processo é feita no navegador (`painel_comprovantes.html`):

1. Os comprovantes ficam em memória (`comprovantesEmMemoria`), com filtros e ordenação por página, credor, valor e data.
2. Credor, valor e data de cada linha são campos editáveis, e o que segue para o servidor é o **valor lido do DOM** no momento do envio. As edições **não são gravadas em memória**: qualquer filtro ou ordenação redesenha a tabela com os valores extraídos e descarta o que o operador digitou ([BUG-033](../qualidade/bugs_conhecidos.md#bug-033)).
3. O operador marca um ou mais comprovantes. A soma dos valores selecionados é recalculada a cada marcação, lendo o campo de valor de cada linha no DOM. Um comprovante selecionado mas oculto por filtro entra na soma como R$ 0,00 e vai no payload com credor e data vazios (BUG-033).
4. Processos cujo `valor_liquido` difere da soma em **menos** de R$ 0,01 recebem destaque (`selecionavel-ativo`) — é esse o **critério de associação**: valor, não credor.
5. Ao clicar num processo, `solicitarVinculo` bloqueia a operação se não houver comprovantes carregados/selecionados ou se `|soma − valor_liquido| > 0,01`, mostrando a diferença. Com diferença de exatamente R$ 0,01 o processo não é destacado, mas o vínculo é aceito ([BUG-042](../qualidade/bugs_conhecidos.md#bug-042)).
6. Após confirmação, envia `POST` JSON:

```json
{
  "processo_id": 123,
  "comprovantes": [
    {"temp_path": "temp/temp_comprovante_ab12cd34_pag1.pdf", "valor_pago": 1500.0,
     "credor_nome": "FORNECEDOR X", "data_pagamento": "2026-11-28"}
  ]
}
```

Vários comprovantes podem compor um único processo (pagamento parcelado em mais de uma transação). Em caso de sucesso, os comprovantes usados e o processo saem das listas, sem recarregar a página. Qualquer resposta que não seja JSON (500, 404, 403) cai no `.catch` e aparece como **"Erro de conexão"** ([BUG-034](../qualidade/bugs_conhecidos.md#bug-034)).

!!! note "Número do comprovante — BUG-039"
    `numero_comprovante` é extraído no modo `auto` e aceito pela action, mas o front-end atual **não o envia** no payload — o campo é gravado como `NULL`. Ver [BUG-039](../qualidade/bugs_conhecidos.md#bug-039).

!!! danger "`temp_path` controlado pelo cliente — BUG-032"
    O `temp_path` enviado é usado pela action sem validação: qualquer caminho existente no storage é lido e anexado ao processo, não apenas os arquivos de `temp/`. Ver [BUG-032](../qualidade/bugs_conhecidos.md#bug-032).

## 8. Vinculação (`vincular_comprovantes_action`)

### 8.1 Validações prévias

| Condição | Resposta |
|---|---|
| `processo_id` ausente | `"ID do processo não informado."` |
| `comprovantes` vazio | `"Nenhum comprovante enviado."` |
| Processo inexistente | HTTP 404 (página HTML, não JSON) |
| Status ≠ `LANÇADO - AGUARDANDO COMPROVANTE` | `"Processo #N não está no status correto..."` |
| Corpo não-JSON | `"JSON inválido no corpo da requisição."` |

O processo é lido e o status é checado **fora** da transação e sem `select_for_update`; duas submissões simultâneas para o mesmo processo podem passar ambas pela checagem ([BUG-035](../qualidade/bugs_conhecidos.md#bug-035)).

### 8.2 Gravação

1. Obtém (ou cria) o `TiposDeDocumento` **"Comprovante de Pagamento"** — ainda fora da transação.
2. Abre `transaction.atomic` e, para cada comprovante (itens sem `temp_path` ou cujo arquivo não existe mais no storage são **ignorados silenciosamente** — [BUG-037](../qualidade/bugs_conhecidos.md#bug-037)):
    - lê o arquivo indicado por `temp_path` (sem validar o caminho — BUG-032);
    - cria `DocumentoProcesso` (`tipo` = Comprovante de Pagamento, `ordem=99`, arquivo `Comprovante_Proc_<id>_<n>.pdf`);
    - cria `ComprovantePagamento` com `credor_nome`, `valor_pago`, `data_pagamento`, `numero_comprovante` e cópia do mesmo arquivo. **Não informa `tipo`**, que é obrigatório em `DocumentoBase`; a criação falha com `IntegrityError`, que não é capturado (HTTP 500, transação desfeita) — [BUG-009](../qualidade/bugs_conhecidos.md#bug-009).
3. `processo.avancar_status(PAGO - EM CONFERÊNCIA, usuario=request.user)`, que:
    - executa o turnpike (seção 8.3) e lança `ValidationError` se ele reprovar;
    - grava o novo status (histórico atribuído ao usuário);
    - dispara `gerar_documentos_automaticos_processo` e `sincronizar_relacoes_apos_transicao`. Ao entrar em `PAGO`, os hooks de `verbas_indenizatorias` **geram os anexos** de cada verba vinculada (PCD de diárias, requerimento de reembolso de combustível, recibos de jeton e de auxílio-representação) e **marcam essas verbas como `PAGA`**. Os hooks de `suprimentos` são neutros nessa transição.
4. Se algum comprovante trouxe data, a **primeira data não vazia** vira `processo.data_pagamento`. Esse passo roda **depois** de `avancar_status`, então os hooks do passo 3 ainda veem a data anterior (hoje nenhum deles a usa).
5. Com a nova data, re-salva as retenções das notas fiscais cujo código tem `regra_competencia = "pagamento"`. O `save()` de `RetencaoImposto` recalcula `competencia` como o 1º dia do mês da data-base, que é a **`data_pagamento` da própria retenção, se preenchida**, e só na falta dela a `data_pagamento` do processo.

Depois do commit, os arquivos temporários usados são removidos (falhas só geram `warning`). Cada vinculação registra `mutation=vincular_comprovantes` no log e o histórico (`simple_history`) atribui a mudança de status ao usuário.

### 8.3 Turnpike `LANÇADO - AGUARDANDO COMPROVANTE → PAGO - EM CONFERÊNCIA`

Definido em `apps/pagamentos/validators.py` (`verificar_turnpike`), repete no servidor a validação do front-end:

- precisa existir ao menos um `DocumentoProcesso` do tipo "COMPROVANTE DE PAGAMENTO" (garantido pelo passo 2 quando ao menos um arquivo foi gravado);
- exceto quando o nome do tipo de pagamento contém **SUPRIMENTO**, a soma de `ComprovantePagamento.valor_pago` do processo deve igualar o `valor_liquido` com tolerância de R$ 0,01 — a soma considera **todos** os comprovantes já ligados ao processo;
- quando o nome do tipo de pagamento contém **IMPOSTO**, todas as retenções precisam estar com documentação completa (`validar_completude_recolhimento_impostos`; ver [BUG-015](../qualidade/bugs_conhecidos.md#bug-015)).

Se o turnpike falhar, `ValidationError` desfaz a transação inteira (nenhum documento fica gravado e os temporários são preservados).

!!! warning "Tratamento de erro — BUG-034"
    A action captura apenas `json.JSONDecodeError`, `OSError`, `TypeError` e `ValueError`. O `ValidationError` do turnpike e o `IntegrityError` do BUG-009 não são capturados e resultam em HTTP 500; o 404 de processo inexistente e o 403 de falta de permissão também não são JSON. No navegador, a falha de `r.json()` aparece como "Erro de conexão" em vez da mensagem de validação. Ver [BUG-034](../qualidade/bugs_conhecidos.md#bug-034).

## 9. Ciclo de vida dos arquivos temporários

- São criados em `temp/` a cada fatiamento (nos dois modos).
- Só são removidos quando usados numa vinculação bem-sucedida.
- Páginas não vinculadas, ou PDFs fatiados e abandonados, **permanecem** em `temp/` — não há rotina de limpeza ([BUG-040](../qualidade/bugs_conhecidos.md#bug-040)). Esses arquivos contêm dados bancários e CPF/CNPJ de terceiros.
- São referenciados por URL direta de `/media/`, inacessível atrás do nginx (BUG-036).
- O conteúdo vinculado é persistido duas vezes (no `DocumentoProcesso` e no `ComprovantePagamento`).

## 10. Defeitos conhecidos e pontos de evolução

Defeitos registrados em [Registro de Defeitos Conhecidos](../qualidade/bugs_conhecidos.md), na ordem sugerida de correção:

| Ordem | ID | Sev. | Resumo |
|---|---|---|---|
| 1 | [BUG-032](../qualidade/bugs_conhecidos.md#bug-032) | S1 | Validar `temp_path` (só `temp/temp_comprovante_*.pdf`) |
| 2 | [BUG-010](../qualidade/bugs_conhecidos.md#bug-010) / [BUG-001](../qualidade/bugs_conhecidos.md#bug-001) | S1 | Restabelecer as rotas em `apps/pagamentos/urls.py` |
| 3 | [BUG-009](../qualidade/bugs_conhecidos.md#bug-009) | S1 | Informar `tipo` ao criar `ComprovantePagamento` |
| 4 | [BUG-034](../qualidade/bugs_conhecidos.md#bug-034) | S2 | Capturar `ValidationError` e tratar respostas não-JSON no front |
| 5 | [BUG-033](../qualidade/bugs_conhecidos.md#bug-033) | S2 | Guardar edições em memória e calcular soma/payload a partir dela |
| 6 | [BUG-035](../qualidade/bugs_conhecidos.md#bug-035) | S2 | Checar status dentro do `atomic` com `select_for_update` |
| 7 | [BUG-036](../qualidade/bugs_conhecidos.md#bug-036) | S3 | Servir temporários por view autenticada |
| 8 | [BUG-037](../qualidade/bugs_conhecidos.md#bug-037) | S3 | Recusar vinculação com arquivo ausente |
| 9 | [BUG-038](../qualidade/bugs_conhecidos.md#bug-038) | S3 | Regex tolerante (caixa, acento, `X`) e comparação por dígitos |
| 10 | [BUG-039](../qualidade/bugs_conhecidos.md#bug-039) | S3 | Enviar `numero_comprovante` no payload |
| 11 | [BUG-040](../qualidade/bugs_conhecidos.md#bug-040) | S3 | Limpar periodicamente `temp/temp_comprovante_*` |
| 12 | [BUG-041](../qualidade/bugs_conhecidos.md#bug-041) | S3 | Limitar tamanho e páginas do upload |
| 13 | [BUG-042](../qualidade/bugs_conhecidos.md#bug-042) | S4 | Unificar a tolerância de destaque e de bloqueio |

Os testes que reproduzem esses defeitos ficam em `tests/fluxos/test_comprovantes_pagamento.py` e `tests/fluxos/test_pagamentos_fluxo_feliz.py`. Os defeitos que vivem só no JavaScript (BUG-033, BUG-039, BUG-042) e os de operação (BUG-035, BUG-040, BUG-041) não têm reprodução automatizada.

Pontos de evolução que não são defeitos:

- Avaliar suporte a comprovantes com mais de uma página ou mais de um comprovante por página.
- Mover o template para `apps/pagamentos/templates/`.
- Persistir o arquivo uma única vez (hoje duplicado em `DocumentoProcesso` e `ComprovantePagamento`).
- Gravar `data_pagamento` antes de `avancar_status`, para que futuros hooks de transição vejam a data correta.
- Remover os imports sem uso de `apis.py` (`json`, `ValidationError`, `transaction`, `ContentFile`, `default_storage`, `get_object_or_404` e os modelos).

## Referências

- [Inventário de Actions — Pagamentos / Payment](inventario_actions_pagamentos_payment.md#namespace-paymentcomprovantes)
- [Fluxo de Pagamentos](../fluxos/pagamentos.md)
- [Retenções](../fluxos/retencoes.md)
- [Gestão de Documentos e Armazenamento](../arquitetura/gestao_documentos_armazenamento.md)
- [Registro de Defeitos Conhecidos](../qualidade/bugs_conhecidos.md)
