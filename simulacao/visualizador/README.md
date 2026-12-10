# Visualizador de rodadas

Playback, no navegador, de uma rodada da simulação já concluída: escritório 2D com as pessoas de
`acervo/mundo/pessoas.yaml` nas mesas e uma animação por ação. Plano, contrato dos artefatos e roteiro em
[`PLANO.md`](PLANO.md).

## Situação

Entregas 1 a 4 de 5: normalizador, `cena.json` em cada rodada, servidor local, player em texto e escritório em
pixel-art (Canvas) com as pessoas nas mesas, destaque de quem age e de quem recebe a pasta e balão com o ícone
da categoria. Clicar numa mesa leva à próxima ação daquela pessoa. Sobre o avatar de quem age, um balão diz o que está sendo feito
("Empenhando o processo 6 (C02)"), o resultado ("Processo 6 empenhado com sucesso → AGUARDANDO LIQUIDACAO" ou
"Processo 15 não lançado para pagamento: <motivo da tela>") e o encaminhamento ("Encaminhado a Isabel Costa
(Fiscais) para atestar a nota"). A tela de animação tem tamanho fixo (960 × 504 px) e a caixa de observações
rola por dentro. A animação completa (pastas andando,
telefone, moedas, travamento) vem na entrega 5. Rodadas sem `cena.json` (anteriores) abrem com as chegadas
tiradas do YAML dos casos.

## Como abrir (Codespaces ou local)

```bash
python manage.py simular C01 C02                 # gera uma rodada, sem IA
python -m simulacao.visualizador                 # http://localhost:8765/
python -m simulacao.visualizador --pasta ~/rodadas_guardadas --porta 8766   # outras pastas de rodadas
```

No Codespaces, a porta aparece em "Portas" com "Abrir no navegador" (fica privada). Também é possível
arrastar `trace.jsonl`, `resumo.json`, `agentes.jsonl` e `cena.json` para a página, ou usar "Abrir
arquivos…": o texto vai ao servidor só para normalizar, nada é gravado.

Controles: espaço (tocar/pausar), ← → (passo), ↓ (próximo dia), Home/End, velocidade, filtro por caso
(também `?caso=C02` na URL), clique na linha do tempo para pular.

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
| `static/` | `index.html`, `estilo.css` e `js/` (`dados.js`, `reprodutor.js`, `hud.js`, `principal.js`, `palco.js`, `mapa.js`, `sprites.js`); texto sempre por `textContent` ou `fillText` |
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
pytest tests/simulacao/test_visualizador_normalizar.py tests/simulacao/test_visualizador_servidor.py tests/simulacao/test_visualizador_planta.py tests/simulacao/test_visualizador_narrativa.py
```
