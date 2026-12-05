# Gestão de Documentos e Armazenamento

Este documento descreve como o GeCap gerencia anexos/documentos no backend: validação, persistência no storage, convenção de pastas, acesso seguro e comportamento no sistema de arquivos.

## 1. Visão geral técnica

No Django, os anexos são armazenados em `FileField` e o banco salva apenas o caminho relativo do arquivo (por exemplo: `pagamentos/2026/proc_123/nota.pdf`).

No GeCap, o fluxo padrão é:

1. Upload via formulário (`multipart/form-data`) em uma `action` (POST).
2. Validação de conteúdo binário por MIME real (`magic bytes`) em `validar_arquivo_seguro`.
3. Definição do caminho lógico por `upload_to` (na maioria dos casos via `caminho_documento`).
4. Persistência do arquivo no storage ativo e do caminho relativo no banco.
5. Leitura/preview/download preferencialmente por endpoint seguro contextual.

## 2. Onde os arquivos ficam fisicamente

Configuração central em `settings.py`:

- `MEDIA_URL = "/media/"`
- `MEDIA_ROOT = BASE_DIR / "media"`

Em desenvolvimento local, os arquivos ficam no diretório do projeto:

- `./media/<caminho_relativo_salvo_no_campo>`

Em Docker Compose (ambiente padrão do projeto), o caminho efetivo dentro dos containers é:

- Web/Nginx: `/app/media/`
- Volume nomeado: `media_volume`

Ou seja: o banco continua guardando caminho relativo, e o arquivo real fica materializado no volume Docker.

## 3. Convenção de pastas (upload_to)

### 3.1 Convenção canônica compartilhada: `caminho_documento`

A maior parte dos documentos usa `commons.shared.storage_utils.caminho_documento`.

Ele sanitiza o nome e organiza por contexto de negócio:

- Processo (`instance.processo`): `pagamentos/<ano>/proc_<id>/<arquivo>`
- Prestação de diária (`instance.prestacao`): `verbasindenizatorias/prestacoes/prestacao_<id>/<arquivo>`
- Diária: `verbasindenizatorias/diarias/diaria_<id>/<arquivo>`
- Reembolso: `verbasindenizatorias/reembolsos/reembolso_<id>/<arquivo>`
- Jeton: `verbasindenizatorias/jetons/jeton_<id>/<arquivo>`
- Auxílio: `verbasindenizatorias/auxilios/auxilio_<id>/<arquivo>`
- Despesa de suprimento: `suprimentosdefundos/suprimento_<id>/despesas/<arquivo>`
- Suprimento (demais documentos): `suprimentosdefundos/suprimento_<id>/<arquivo>`
- Fallback: `documentos_avulsos/<arquivo>`

### 3.2 Pastas especiais fora do helper canônico

Alguns modelos usam `upload_to` fixo/específico:

- Consolidado final do processo: `processos_arquivados/`
- Devoluções processuais: `devolucoes/`
- Assinatura eletrônica (rascunho): `assinaturas_rascunho/`
- Assinatura eletrônica (assinado): `documentos_assinados/`
- Fiscal (pagamento de imposto): `fiscal/pagamentos_impostos/<YYYY-MM>/<arquivo>`
- Temporários de split PDF: `temp/`

## 4. Higienização de nome de arquivo e prevenção de path traversal

Antes de montar o caminho, o sistema aplica `_safe_filename`:

- remove diretórios embutidos no nome enviado (usa basename POSIX);
- normaliza para nome válido via `get_valid_filename`;
- aplica fallback para `arquivo` quando necessário.

Com isso, um nome malicioso como `../../etc/passwd` nao cria caminhos fora do storage.

## 5. Validação de tipo de arquivo (conteúdo real)

O validador compartilhado `validar_arquivo_seguro` aceita apenas:

- `application/pdf`
- `image/jpeg`
- `image/png`

A validação e baseada em assinatura binaria (magic bytes), nao apenas extensao.

## 6. Como o acesso aos arquivos e controlado

O sistema possui endpoint dedicado de download seguro:

- URL: `/documentos/secure/<tipo_documento>/<documento_id>/`
- View: `apps.pagamentos.views.security.download_arquivo_seguro`

Comportamento:

1. Resolve o documento pelo tipo (`processo`, `fiscal`, `suprimento`, `verba_*`, etc.).
2. Valida autorizacao contextual (ownership/perfil), com bypass apenas para superuser/auditoria.
3. Registra trilha de acesso em `RegistroAcessoArquivoProcessual`.
4. Valida que o caminho resolvido fica dentro de `MEDIA_ROOT` (proteção contra path traversal).
5. Retorna resposta vazia com o cabeçalho `X-Accel-Redirect: /media/<caminho>`; o nginx entrega o arquivo.
   Sem nginx na frente (ex.: `runserver`), o corpo da resposta fica vazio.

Na maior parte das telas de negocio, os links de visualizacao/download usam esse endpoint seguro.

## 7. Exposição de /media no Nginx

No `nginx/nginx.conf`, `/media/` é um location **interno**:

```nginx
location /media/ {
    internal;
    alias /app/media/;
    add_header X-Content-Type-Options "nosniff";
}
```

Com `internal`, o nginx só entrega arquivos de `/media/` em resposta a um `X-Accel-Redirect` emitido pelo Django (seção 6). Uma requisição direta do navegador a `/media/...` recebe **404**.

Consequência: qualquer tela que use URL direta de media (`arquivo.url` ou `default_storage.url`) não funciona atrás do nginx, embora funcione em desenvolvimento. Novos links para arquivos devem passar por rota segura: `download_arquivo_seguro` para documentos vinculados e `comprovante_temporario_view` para as páginas fatiadas da baixa em lote — ambas usam `resposta_x_accel` (`apps/pagamentos/views/security`).

## 8. Limpeza de arquivos (delete/substituição)

### 8.1 Coberto por sinais/modelos

Para **todos** os documentos com `FileField` no sistema, existe limpeza explícita de arquivo anterior/físico via `_delete_file` em sinais (`pre_save`, `post_delete`). 

#### Modelos cobertos:
- **Documentos de processo**: `DocumentoProcesso` (e subclasses), `DocumentoOrcamentarioProcessual`, `ComprovantePagamento`
- **Documentos de processo consolidado**: `Processo.arquivo_final`
- **Devoluções e suporte**: `DevolucaoProcessual.comprovante`, `AssinaturaEletronica` (ambos os campos)
- **Documentos de verbas indenizatórias**: `DocumentoDiaria`, `DocumentoComprovacao`, `DocumentoReembolso`, `DocumentoJeton`, `DocumentoAuxilio`
- **Documentos de suprimento**: `DocumentoSuprimentoDeFundos`, `DespesaSuprimento`, `PrestacaoContasSuprimento.comprovante_devolucao`
- **Documentos fiscais**: `DocumentoPagamentoImposto` (todos os 3 campos: relatorio, guia, comprovante)

### 8.2 Padronização completa

A partir da versão de produção, **a estratégia de cleanup automático é uniforme** em toda a codebase. Cada modelo com `FileField`:
1. Implementa `@receiver(post_delete)` para remover arquivo ao deletar o registro
2. Implementa `@receiver(pre_save)` para remover versão anterior se o arquivo for sobrescrito

Não há mais exceções ou modelos que dependem do fluxo de negócio para limpeza de arquivos.

## 9. Compatibilidade com storages nao-locais

A camada de serviços evita depender de caminho local de arquivo (`.path`) para operações de leitura/merge.

Exemplo: consolidação de PDFs do processo lê por `doc.arquivo.open("rb")` + `storage.exists(...)`, mantendo compatibilidade com storage remoto (S3, GCS, etc.).

## 10. Resumo operacional

- O banco guarda caminho relativo; o arquivo vive no storage (`MEDIA_ROOT`/volume).
- A convenção de pastas e majoritariamente centralizada em `caminho_documento`.
- O acesso seguro existe e é auditado por registro de acesso.
- `/media/` é `internal` no Nginx: arquivos só saem via rota segura (`X-Accel-Redirect`); links diretos de media respondem 404.
- A validação de upload é por MIME real e bloqueia formatos fora de PDF/JPEG/PNG.
