# Visualizador de rodadas

Playback, no navegador, de uma rodada da simulação já concluída: escritório 2D com as pessoas de
`acervo/mundo/pessoas.yaml` nas mesas e uma animação por ação. Plano, contrato dos artefatos e roteiro em
[`PLANO.md`](PLANO.md).

## Situação

As 5 entregas do plano estão feitas: normalizador, `cena.json` em cada rodada, servidor local, player em texto,
escritório em pixel-art (Canvas) e animação completa.

- Sobre o avatar de quem age, um balão mostra três coisas:
  - o que está sendo feito ("Empenhando o processo 6 (C02)");
  - o resultado ("Processo 6 empenhado com sucesso → AGUARDANDO LIQUIDACAO") ou o motivo da falha;
  - o encaminhamento ("Encaminhado a Isabel Costa (Fiscais) para atestar a nota").
- Cada item tem uma pasta. Ela fica sobre a mesa de quem vai mexer nela a seguir: até 3 empilhadas, depois a
  contagem. Encerrado, o item vai para o Arquivo. Quando a pasta muda de mesa, ela anda até a mesa seguinte.
- Animação por categoria:
  - correio: envelope, pacote ou tela sai da Caixa Postal; o protocolo passa pelo Balcão;
  - digitar: monitor e teclas;
  - anexar: folha e clipe;
  - carimbar: carimbo e visto verde;
  - dinheiro: moeda vai ao Banco ou à Receita; no empenho, fica na mesa;
  - encaminhar: a pasta anda;
  - recusa: avatar balança e aparece um X; no erro do servidor, fumaça e ⚠;
  - conversa: telefone toca com o credor ao lado; "…" do agente Claude; "!" e "?" das observações.
- Item travado: cadeado e Zzz sobre a pasta parada.
- Fim da rodada: placar com os casos por situação e o custo.
- Comportamento da tela:
  - a animação acompanha a velocidade escolhida;
  - no acompanhamento por caso ou por processo, só ficam as pastas da entidade escolhida; por funcionário,
    a mesa da pessoa ganha moldura tracejada;
  - "Reduzir animações" mostra só o quadro final, sem deslocamento.
- A tela de animação tem tamanho fixo (960 × 504 px), e a caixa de observações rola por dentro.
- Clicar numa mesa leva à próxima ação daquela pessoa.
- Rodadas sem `cena.json` (anteriores à entrega 2) abrem com as chegadas tiradas do YAML dos casos.

## Como abrir (Codespaces ou local)

```bash
python manage.py simular C01 C02                 # gera uma rodada, sem IA
python -m simulacao.visualizador                 # http://localhost:8765/
python -m simulacao.visualizador --pasta ~/rodadas_guardadas --porta 8766   # outras pastas de rodadas
```

No Codespaces, a porta aparece em "Portas" com "Abrir no navegador" (fica privada). Também é possível
arrastar `trace.jsonl`, `resumo.json`, `agentes.jsonl` e `cena.json` para a página, ou usar "Abrir
arquivos…": o texto vai ao servidor só para normalizar, nada é gravado.

Controles: espaço (tocar/pausar), ← → (passo), ↓ (próximo dia), Home/End, velocidade, acompanhamento,
clique na linha do tempo para pular.

## Acompanhamento (caso, processo ou funcionário)

Sem escolha, a rodada toca como esteira: todas as ações do dia, pessoa por pessoa, misturando casos. O
seletor "Acompanhar" reduz o playback às batidas de uma entidade, na ordem em que aconteceram:

| Modo | Batidas incluídas |
|---|---|
| caso | todas as do caso, de todos os itens (diária, processo, suprimento etc.) |
| processo | as do item escolhido e as do mesmo caso sem item (chegada dos documentos, achados do caso) |
| funcionário | as em que a pessoa age, recebe documentos ou recebe a pasta |

O fim da rodada fica sempre visível, com o placar. Ao escolher uma entidade, o playback volta para a
primeira batida dela; ao voltar para "tudo", continua do ponto atual.

- Acima da linha do tempo, uma ficha resume a entidade: caso, estado final, período e número de ações; no
  modo processo, "Trajeto completo" lista os estados e as pessoas por que a pasta passou.
- Na linha do tempo, cada ação que muda o estado do item mostra o novo estado (⇒).
- Na caixa de observações, os botões "Acompanhar" fixam o processo, o caso ou a pessoa da batida atual.
- Na URL: `?caso=C02`, `?processo=processo:4` ou `?pessoa=elisa_souza`.
## Vista de leitura

"Ver: leitura" troca o escritório e a caixa de observações por um registro formal em texto das batidas
visíveis (a rodada inteira ou a entidade acompanhada): atos numerados, agrupados por dia, cada um com autor,
caso e item, resultado, mudança de estado (só quando muda) e encaminhamento. Chegadas trazem o conteúdo e
quem recebeu; observações, itens parados e o fim da rodada também entram. As conversas internas dos agentes
de IA ficam de fora. O ato atual do playback fica destacado; clicar num ato leva o playback até ele.
"Baixar texto" gera o mesmo registro em `.txt`. Na URL: `?vista=leitura`. Regras em `static/js/leitura.js`
(sem DOM), tela em `static/js/leitura_tela.js`, testes em `tests/simulacao/test_visualizador_leitura.py`.

## Regras do acompanhamento

- Regras em `static/js/acompanhar.js` (sem DOM), testadas no Node em
  `tests/simulacao/test_visualizador_acompanhar.py`.

Linha do tempo em JSON, sem servidor:

```bash
python -m simulacao.visualizador --json simulacao/saidas/<data-hora> [--resumo]
```

Não importa Django: lê os arquivos da rodada e o YAML do acervo.

## Arquivos

| Arquivo | Conteúdo |
|---|---|
| `artefatos.py` | Leitura tolerante de `trace.jsonl`, `resumo.json`, `agentes.jsonl` e `cena.json` (linha inválida vira aviso) |
| `categorias.py` | Ação → uma das 8 categorias de animação; tabela explícita e reserva por prefixo |
| `narrativa.py` | Frase de cada ação, chegada e evento: fazendo, resultado (ou motivo da falha) e encaminhamento |
| `normalizar.py` | Junta os artefatos numa lista de batidas ordenada, com chegadas, conversas, achados, entregas entre mesas e o fim da rodada |
| `servidor.py` | Servidor stdlib: página, `/api/rodadas`, `/api/rodadas/<id>`, `POST /api/normalizar`; CSP e caminhos restritos |
| `static/` | `index.html`, `estilo.css` e `js/` (`dados.js`, `reprodutor.js`, `hud.js`, `principal.js`, `acompanhar.js`, `leitura.js`, `leitura_tela.js`, `palco.js`, `animacoes.js`, `mapa.js`, `sprites.js`); texto sempre por `textContent` ou `fillText` |
| `static/sprites/sprites.json` | Pixel-art em texto: paleta e sprites de 16 × 16 (pessoa, mesa, objetos). Letras de `variaveis` mudam por pessoa |
| `planta.json` | Zonas, mesas, objetos, mesa de cada pessoa e zona por grupo do GeCap |

## Acrescentar uma pessoa ou mesa

Pessoa nova no `pessoas.yaml` não exige mudança: recebe a primeira mesa livre da zona do seu grupo
(`zona_por_grupo`), ou um hot desk se não tiver grupo, ou uma mesa avulsa. Para fixar a mesa, inclua a pessoa
em `planta.json` → `pessoas`. Mesa nova: `planta.json` → `mesas`, com zona e posição em blocos. Aparência do avatar:
`planta.json` → `pessoas.<chave>.aparencia` (`cabelo`, `pele`, `roupa`, `calca`, `acessorio`, `oculos`); sem
ela, a cor sai do nome. Paredes são o contorno de cada zona; `portas` abre trechos delas (`[x, y, largura, 0]`
na horizontal, `[x, y, 0, altura]` na vertical).

## Testes

```bash
pytest tests/simulacao/test_visualizador_normalizar.py tests/simulacao/test_visualizador_servidor.py tests/simulacao/test_visualizador_planta.py tests/simulacao/test_visualizador_narrativa.py tests/simulacao/test_visualizador_animacoes.py
```

O teste das pastas roda `animacoes.js` no Node, quando ele está instalado; sem Node, esse teste é pulado.
