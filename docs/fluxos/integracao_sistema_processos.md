# Integração com o sistema de processos (1Doc)

Fase D do [plano de integração](../arquitetura/plano_integracao_sistema_processos.md) (seções 5 e 6).
O GeCap conversa com o sistema de processos da instituição por um **adaptador genérico**. Hoje há duas
implementações: **nenhum** (padrão, nada sai do GeCap) e **falso** (um "1Doc" de mentira guardado no
banco, para testes e desenvolvimento). A implementação real (`umdoc.py`) entra na fase E, quando a
Softplan entregar a documentação da API; o resto do GeCap não muda.

## Configuração (`.env`)

| Variável | Para quê |
|---|---|
| `SISTEMA_PROCESSOS_BACKEND` | Classe do adaptador. Padrão: `...sem.SemSistemaProcessos`. Desenvolvimento: `...falso.SistemaProcessosFalso`. |
| `SISTEMA_PROCESSOS_URL`, `SISTEMA_PROCESSOS_TOKEN` | Endereço e credencial da API (implementação real). |
| `SISTEMA_PROCESSOS_ASSUNTO_REGISTRO` | Assunto/classe usado ao registrar processo criado só no GeCap. |
| `SISTEMA_PROCESSOS_WEBHOOK_SEGREDO` | Segredo do aviso assinado (HMAC-SHA256). Vazio: aviso recusado. |
| `SISTEMA_PROCESSOS_URL_GECAP` | Endereço público do GeCap nos links enviados. |
| `SISTEMA_PROCESSOS_MAX_TENTATIVAS` | Tentativas automáticas de um envio (padrão 8). |
| `SISTEMA_PROCESSOS_ALERTA_DIAS` | Dias para devolução sem resposta e envio com erro virarem divergência (padrão 7). |
| `SISTEMA_PROCESSOS_EXIGE_REGISTRO_PARA_ARQUIVAR` | Arquivar exige registro confirmado (CRECI-SC: ligar com o 1Doc). |

Cron do servidor: `manage.py sistema_processos_enviar` e `manage.py sistema_processos_receber` a cada
poucos minutos; `manage.py sistema_processos_conciliar` uma vez por dia (sai com código 1 se houver
divergência).

## Identificação unívoca

Todo processo recebe um **número GeCap** imutável (`GECAP-AAAA/NNNNNN`) e um UUID. O GeCap grava, em
`ReferenciaExterna`, o id interno e o protocolo do processo no sistema externo. O banco recusa a
ambiguidade: um registro externo só se liga a um objeto, e um processo só tem um processo principal
ativo. O Hub mostra o número GeCap e o protocolo externo (com link).

## Entrada: demandas

- **Busca periódica** e **aviso assinado** (`POST /integracoes/sistema-processos/aviso/`, cabeçalho
  `X-Assinatura` = HMAC-SHA256 do corpo) chegam ao mesmo serviço. O aviso só diz qual demanda mudou;
  o conteúdo é buscado pelo adaptador.
- Idempotente pelo id externo: receber duas vezes não duplica. O hash de cada documento é gravado.
- **Devolução**: a justificativa vai ao remetente pelo sistema externo. A correção chega na **mesma**
  demanda (transição automática `receber_reenvio`), só com os documentos novos.
- **Aceite**: a origem é avisada com o número GeCap e o link. Demanda **juntada** a processo já
  registrado vira **apenso** do processo principal; juntada antes do registro é apensada no registro.

## Saída: registro, complementos e parecer

- **Registro** (efeito `registrar_no_sistema_processos` em `contabilizar`): PDF com capa de
  metadados e **manifesto** (SHA-256 de cada documento) seguida do consolidado. Se a demanda veio do
  sistema externo, o registro vai no **mesmo** processo dela; senão, cria um processo novo. Antes de
  criar, procura pelo número GeCap: se a resposta de um envio anterior se perdeu, só grava a
  referência. O hash do PDF registrado e o manifesto ficam no processo e aparecem no dossiê do
  Conselho.
- **Achados posteriores** (valor a receber, contingência aprovada, cancelamento depois do registro)
  viram **documento complementar** juntado ao processo registrado. Processo que veio do sistema
  externo e foi cancelado antes do registro é registrado como cancelado (nada fica órfão lá).
- **Parecer do Conselho Fiscal**: a presidência envia minuta + dossiê para assinatura (botão na
  reunião). Quando o parecer volta assinado, o GeCap anexa o PDF, aprova a pauta em lote e conclui a
  reunião (mesmas regras do upload manual: 100% analisado, sem diligência).

## Fila de envios (outbox)

Os efeitos só gravam um `EnvioExterno` na transação; o envio pela rede acontece depois do commit e,
se falhar, é repetido com espera crescente. Um sistema externo fora do ar nunca impede um pagamento.
O UUID do envio é a chave de idempotência.

## Tela Integrações e conciliação

**Integrações** (permissão `integracoes.pode_administrar_integracoes`): envios por situação, com
"Reenviar" e "Desistir" (com justificativa), referências, "Sincronizar agora" e, com o sistema falso,
um formulário para simular uma demanda chegando.

**Conciliação** (tela e planilha): processos sem registro confirmado, órfãos do sistema externo,
referências quebradas, dados divergentes (credor, valor líquido, cancelado), hash divergente,
devoluções sem resposta e envios com erro antigos. Zero divergências é a evidência de que os dois
sistemas batem.

## Código

- Adaptador: `commons/integracoes/sistema_processos/` (`base.py`, `dtos.py`, `sem.py`, `falso.py`).
- Fila, conciliação, telas e comandos: `commons/integracoes/`.
- Demandas: `apps/demandas/integracao_sistema_processos.py`; processo e parecer:
  `apps/pagamentos/integracao_sistema_processos.py`.
- Testes: `tests/integracoes/test_contrato_sistema_processos.py` (contrato; com
  `SISTEMA_PROCESSOS_CONTRATO_BACKEND` roda contra a homologação real) e
  `tests/fluxos/test_integracao_sistema_processos.py` (ponta a ponta com o falso).

Fora desta fase: desmembramento de uma demanda em vários processos (sem API, a triagem devolve
pedindo envios separados) e a implementação real do 1Doc (fase E).
