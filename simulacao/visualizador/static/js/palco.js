// Palco: o escritório em Canvas. Pixel-art em resolução lógica (16 px por bloco), ampliado por fator inteiro;
// nomes e placas em texto nítido por cima. Mesas, avatares (respiração leve), pastas sobre as mesas e no Arquivo,
// destaque de quem age e de quem recebe, animação da categoria (animacoes.js), balão com a narrativa e placar
// no fim. O texto vem dos dados por fillText.
import { mostraPasta } from "./acompanhar.js";
import { animar, deslocamentoDoAtor, pastaEmTransito, posicoesDasPastas } from "./animacoes.js";
import { desenharFundo, posicaoDe } from "./mapa.js";
import { iconeDe, linhasDaBatida } from "./hud.js";
import { Sprites } from "./sprites.js";

const ESCALA = 3;
const CORES = { ativo: "#ffd166", destino: "#6cb4ee", falha: "#ff6b6b", texto: "#f7f1e3", sombra: "#1a1423",
  seguida: "#c77dff" };
const DESLOCAMENTO_PESSOA = 8; // a pessoa senta atrás da mesa: o corpo entra 8 px no bloco da mesa
const LUGARES = { mundo: "caixa_postal", arquivo: "arquivo", banco: "banco", receita: "receita", telefone: "telefone",
  balcao: "balcao" };
const PASTAS_VISIVEIS = 3; // por mesa; acima disso, mostra a contagem
const SITUACOES = [["CONFERE", "🏅 Confere"], ["DEFEITO_PASSOU", "⚠ Defeito passou"], ["DIVERGE", "≠ Diverge"],
  ["TRAVADO", "🔒 Travado"], ["NAO_COBERTO", "— Não coberto"]];

export class Palco {
  constructor(container, planta, sprites) {
    this.planta = planta;
    this.sprites = sprites;
    this.bloco = planta.bloco || 16;
    this.tela = document.createElement("canvas");
    this.tela.className = "palco-canvas";
    this.tela.width = planta.largura * this.bloco * ESCALA;
    this.tela.height = planta.altura * this.bloco * ESCALA;
    this.tela.setAttribute("role", "img");
    this.tela.setAttribute("aria-label", "Escritório: mesas e pessoas da rodada");
    container.replaceChildren(this.tela);
    this.ctx = this.tela.getContext("2d");
    this.fundo = desenharFundo(planta, sprites);
    this.pessoas = [];
    this.batida = null;
    this.linhaDoTempo = { batidas: [], casos: {}, rodada: {} };
    this.pastas = new Map();
    this.filtro = { modo: "", valor: "" };
    this.duracao = 630;
    this.inicio = 0;
    this.reduzido = false;
    this.aoClicar = null;
    this.quadro = 0;
    this.tela.addEventListener("click", (e) => this._clique(e));
    this._laco = this._laco.bind(this);
    requestAnimationFrame(this._laco);
  }

  static async criar(container, planta) {
    return new Palco(container, planta, await Sprites.carregar());
  }

  montar(linhaDoTempo) {
    const aparencias = this.planta.pessoas || {};
    this.pessoas = (linhaDoTempo.elenco || []).map((p) => {
      const posicao = posicaoDe(this.planta, p.mesa) || { x: 0, y: 0 };
      return { ...p, x: posicao.x, y: posicao.y,
        aparencia: (aparencias[p.chave] || {}).aparencia || Sprites.aparenciaPadrao(p.chave) };
    }).sort((a, b) => a.y - b.y || a.x - b.x);
    this.linhaDoTempo = linhaDoTempo;
    this.batida = null;
    this.pastas = new Map();
    this.desenhar();
  }

  mostrar(batida) {
    this.batida = batida;
    this.pastas = batida ? posicoesDasPastas(this.linhaDoTempo.batidas || [], batida.i) : new Map();
    this.inicio = performance.now();
    this.desenhar();
  }

  // Duração da animação de uma batida (acompanha a velocidade do reprodutor).
  definirDuracao(ms) {
    this.duracao = Math.max(80, Number(ms) || 630);
  }

  // Acompanhamento: no modo caso/processo só ficam as pastas da entidade; no modo pessoa, a mesa dela ganha moldura.
  filtrar(filtro) {
    this.filtro = { modo: (filtro && filtro.modo) || "", valor: (filtro && filtro.valor) || "" };
    this.desenhar();
  }

  // Usado pelas animações: a batida do caso acompanhado (ou de qualquer caso fora do modo caso) anima.
  mostraCaso(caso) {
    return this.filtro.modo !== "caso" || !this.filtro.valor || !caso || caso === this.filtro.valor;
  }

  get progresso() {
    if (this.reduzido || !this.batida) return 1;
    return Math.min(1, (performance.now() - this.inicio) / this.duracao);
  }

  // Ponto (em blocos) onde fica cada ator: mesa da pessoa ou objeto do mundo.
  lugarDe(chave) {
    const pessoa = this.pessoas.find((p) => p.chave === chave);
    if (pessoa) return { x: pessoa.x, y: pessoa.y, pessoa };
    const objeto = (this.planta.objetos || {})[LUGARES[chave]];
    return objeto ? { x: objeto.x, y: objeto.y } : null;
  }

  // Centro (em pixels lógicos) do tampo da mesa de uma pessoa ou de um objeto do mundo.
  centroDe(chave) {
    const lugar = this.lugarDe(chave);
    return lugar ? { x: (lugar.x + 0.5) * this.bloco, y: lugar.y * this.bloco + 4 } : null;
  }

  // Onde a pasta de um item está estacionada agora (para o cadeado e o Zzz).
  centroDaPasta(ref) {
    const pasta = this.pastas.get(ref);
    return pasta ? this.centroDe(pasta.com) : null;
  }

  // Primitivas em pixels lógicos, usadas pelas animações.
  sprite(nome, x, y, aparencia = null) {
    const imagem = this.sprites.imagem(nome, aparencia);
    if (imagem) this.ctx.drawImage(imagem, Math.round(x) * ESCALA, Math.round(y) * ESCALA,
      imagem.width * ESCALA, imagem.height * ESCALA);
  }

  retangulo(x, y, largura, altura, cor, contorno = null) {
    const { ctx } = this;
    ctx.fillStyle = cor;
    ctx.fillRect(Math.round(x) * ESCALA, Math.round(y) * ESCALA, largura * ESCALA, altura * ESCALA);
    if (contorno) {
      ctx.strokeStyle = contorno;
      ctx.lineWidth = ESCALA;
      ctx.strokeRect(Math.round(x) * ESCALA, Math.round(y) * ESCALA, largura * ESCALA, altura * ESCALA);
    }
  }

  linha(pontos, cor, espessura = 1) {
    const { ctx } = this;
    ctx.strokeStyle = cor;
    ctx.lineWidth = espessura * ESCALA;
    ctx.beginPath();
    pontos.forEach(([x, y], k) => (k ? ctx.lineTo(x * ESCALA, y * ESCALA) : ctx.moveTo(x * ESCALA, y * ESCALA)));
    ctx.stroke();
  }

  circulo(x, y, raio, cor, contorno = null) {
    const { ctx } = this;
    ctx.beginPath();
    ctx.arc(x * ESCALA, y * ESCALA, raio * ESCALA, 0, Math.PI * 2);
    ctx.fillStyle = cor;
    ctx.fill();
    if (contorno) {
      ctx.strokeStyle = contorno;
      ctx.lineWidth = ESCALA * 0.7;
      ctx.stroke();
    }
  }

  texto(texto, x, y, { tamanho = 9, cor = CORES.texto } = {}) {
    this._texto(texto, x * ESCALA, y * ESCALA, { tamanho, cor, negrito: true });
  }

  _laco(tempo) {
    const quadro = this.reduzido ? 0 : Math.floor(tempo / 600) % 2;
    const animando = !this.reduzido && this.batida && performance.now() - this.inicio < this.duracao + 50;
    if (quadro !== this.quadro || animando) {
      this.quadro = quadro;
      this.desenhar();
    }
    requestAnimationFrame(this._laco);
  }

  desenhar() {
    const { ctx, bloco } = this;
    const S = ESCALA;
    ctx.imageSmoothingEnabled = false;
    ctx.clearRect(0, 0, this.tela.width, this.tela.height);
    ctx.drawImage(this.fundo, 0, 0, this.fundo.width * S, this.fundo.height * S);

    const b = this.batida;
    const ator = b ? b.ator : "";
    const destino = b ? (b.entrega ? b.entrega.para : b.para) : "";

    // Realce no chão sob quem age e sob quem recebe.
    for (const [chave, cor] of [[destino, CORES.destino], [ator, b && b.ok === false ? CORES.falha : CORES.ativo]]) {
      if (!chave || (chave === ator && cor === CORES.destino)) continue;
      const lugar = this.lugarDe(chave);
      if (!lugar) continue;
      ctx.fillStyle = cor;
      ctx.globalAlpha = 0.45;
      ctx.fillRect((lugar.x * bloco - 3) * S, ((lugar.y - 1) * bloco) * S, (bloco + 6) * S, (bloco * 2 + 2) * S);
      ctx.globalAlpha = 1;
    }

    // Moldura fixa na mesa da pessoa acompanhada.
    const seguida = this.filtro.modo === "pessoa" ? this.lugarDe(this.filtro.valor) : null;
    if (seguida) {
      ctx.strokeStyle = CORES.seguida;
      ctx.lineWidth = 2 * S;
      ctx.setLineDash([4 * S, 3 * S]);
      ctx.strokeRect((seguida.x * bloco - 4) * S, ((seguida.y - 1) * bloco - 1) * S, (bloco + 8) * S, (bloco * 2 + 4) * S);
      ctx.setLineDash([]);
    }

    // Pessoas atrás das mesas, de cima para baixo.
    const t = this.progresso;
    for (const pessoa of this.pessoas) {
      const ativa = pessoa.chave === ator;
      const sprite = this.sprites.imagem(this.quadro && ativa ? "pessoa_b" : "pessoa", pessoa.aparencia);
      const mesa = this.sprites.imagem(ativa ? "mesa_ativa" : "mesa");
      const px = pessoa.x * bloco + (ativa ? deslocamentoDoAtor(b, t) : 0);
      const py = pessoa.y * bloco;
      if (sprite) ctx.drawImage(sprite, px * S, (py - bloco + DESLOCAMENTO_PESSOA) * S, bloco * S, bloco * S);
      if (mesa) ctx.drawImage(mesa, pessoa.x * bloco * S, py * S, bloco * S, bloco * S);
    }

    this._pastas(t);
    if (b) animar(this, b, t);
    this._rotulos();
    if (b && b.tipo === "parada") this._placar();
    else if (b) this._balao(b);
  }

  // Pastas estacionadas: empilhadas sobre a mesa de quem está com elas (até 3, depois a contagem) e no Arquivo.
  // A pasta em trânsito nesta batida só aparece no destino quando a animação termina.
  _pastas(t) {
    const transito = t < 1 ? pastaEmTransito(this.batida) : null;
    const porLugar = new Map();
    for (const pasta of this.pastas.values()) {
      if (!mostraPasta(this.filtro, pasta) || (transito && transito.ref === pasta.ref)) continue;
      if (!porLugar.has(pasta.com)) porLugar.set(pasta.com, []);
      porLugar.get(pasta.com).push(pasta);
    }
    for (const [chave, pastas] of porLugar) {
      const centro = this.centroDe(chave);
      if (!centro) continue;
      pastas.slice(0, PASTAS_VISIVEIS).forEach((pasta, k) => {
        this.sprite("pasta", centro.x - 2 + k * 2, centro.y - 3 - k * 2);
        if (pasta.travada) this.texto("🔒", centro.x + 9, centro.y - 6, { tamanho: 8 });
      });
      if (pastas.length > PASTAS_VISIVEIS || chave === "arquivo") {
        this.texto(`×${pastas.length}`, centro.x + 18, centro.y + 1, { tamanho: 8, cor: "#ffe28a" });
      }
    }
  }

  // Placar do fim da rodada: contagem de casos por situação e custo.
  _placar() {
    const casos = Object.values(this.linhaDoTempo.casos || {});
    const rodada = this.linhaDoTempo.rodada || {};
    const linhas = SITUACOES.map(([codigo, rotulo]) => [rotulo, casos.filter((c) => c.situacao === codigo).length])
      .filter(([, n]) => n);
    linhas.unshift(["Casos", casos.length]);
    if (rodada.com_ia) linhas.push(["Custo (US$)", Number(rodada.usd || 0).toFixed(2)]);
    const { ctx } = this;
    const largura = 360 * ESCALA / 1.5;
    const altura = (linhas.length * 22 + 70) * ESCALA / 1.5;
    const x = (this.tela.width - largura) / 2;
    const y = (this.tela.height - altura) / 2;
    ctx.fillStyle = "rgba(26, 20, 35, 0.92)";
    ctx.fillRect(x, y, largura, altura);
    ctx.strokeStyle = CORES.ativo;
    ctx.lineWidth = ESCALA;
    ctx.strokeRect(x, y, largura, altura);
    this._texto("Fim da rodada", this.tela.width / 2, y + 14, { tamanho: 14, cor: CORES.ativo, negrito: true });
    linhas.forEach(([rotulo, valor], k) => {
      const ly = y + 60 + k * 22 * ESCALA / 1.5;
      this._texto(rotulo, x + 30, ly, { tamanho: 11, alinhamento: "left" });
      this._texto(String(valor), x + largura - 30, ly, { tamanho: 11, alinhamento: "right", negrito: true });
    });
  }

  _texto(texto, x, y, { tamanho = 11, cor = CORES.texto, alinhamento = "center", negrito = false } = {}) {
    const { ctx } = this;
    ctx.font = `${negrito ? "bold " : ""}${Math.round(tamanho * ESCALA * 0.8)}px "Courier New", monospace`;
    ctx.textAlign = alinhamento;
    ctx.textBaseline = "top";
    ctx.lineWidth = ESCALA;
    ctx.strokeStyle = CORES.sombra;
    ctx.strokeText(texto, x, y);
    ctx.fillStyle = cor;
    ctx.fillText(texto, x, y);
  }

  _rotulos() {
    const S = ESCALA * this.bloco;
    for (const zona of Object.values(this.planta.zonas || {})) {
      const [zx, zy] = zona.retangulo;
      this._texto(String(zona.nome || "").toUpperCase(), zx * S + 10, zy * S + 10,
        { tamanho: 9, alinhamento: "left", cor: "#f2e6c9", negrito: true });
    }
    for (const objeto of Object.values(this.planta.objetos || {})) {
      if (objeto.rotulo) this._texto(objeto.rotulo, (objeto.x + 0.5) * S, (objeto.y + 1) * S + 2, { tamanho: 8 });
    }
    for (const pessoa of this.pessoas) {
      const primeiro = String(pessoa.nome || pessoa.chave).split(" ")[0];
      this._texto(primeiro, (pessoa.x + 0.5) * S, (pessoa.y + 1) * S + 2,
        { tamanho: 9, negrito: true, cor: this.batida && this.batida.ator === pessoa.chave ? CORES.ativo : CORES.texto });
    }
  }

  // Balão sobre o avatar: ícone + o que está fazendo, o resultado e o encaminhamento (ou o motivo da falha).
  _balao(batida) {
    // Chegadas: o balão fica em quem recebe, para não cobrir o caminho do envelope desde a Caixa Postal.
    const recebe = batida.ator === "mundo" ? this.lugarDe(batida.para) : null;
    const lugar = recebe || this.lugarDe(batida.ator) || this.lugarDe(batida.para);
    if (!lugar) return;
    const { ctx } = this;
    const S = ESCALA * this.bloco;
    const fonte = 9 * ESCALA;
    const alturaLinha = Math.round(fonte * 1.25);
    const margem = 4 * ESCALA;
    const larguraMax = Math.min(150 * ESCALA * 2.2, this.tela.width - 2 * margem);
    const icone = iconeDe(batida);
    const recuo = 16 * ESCALA;

    const partes = linhasDaBatida(batida).map((linha) => ({
      ...linha, linhas: this._quebrar(linha.texto, larguraMax - recuo - 2 * margem, linha.negrito, fonte, linha.max),
    }));
    const todas = partes.flatMap((p) => p.linhas.map((texto) => ({ texto, cor: p.cor, negrito: p.negrito })));
    if (!todas.length) return;
    ctx.font = `bold ${fonte}px "Courier New", monospace`;
    const largura = Math.min(larguraMax, recuo + 2 * margem + Math.max(...todas.map((l) => {
      ctx.font = `${l.negrito ? "bold " : ""}${fonte}px "Courier New", monospace`;
      return ctx.measureText(l.texto).width;
    })));
    const altura = todas.length * alturaLinha + 2 * margem;

    const cx = (lugar.x + 0.5) * S;
    const topoAvatar = (lugar.y - (lugar.pessoa ? 1 : 0)) * S;
    let y = topoAvatar - altura - 10;
    const abaixo = y < margem;
    if (abaixo) y = (lugar.y + 1) * S + 26;  // sem espaço acima: vai para baixo do nome
    const x = Math.max(margem, Math.min(this.tela.width - largura - margem, cx - largura / 2));

    ctx.fillStyle = batida.ok === false ? "#fff0f0" : "#fffdf5";
    ctx.strokeStyle = CORES.sombra;
    ctx.lineWidth = ESCALA;
    ctx.beginPath();
    ctx.rect(x, y, largura, altura);
    ctx.fill();
    ctx.stroke();
    ctx.beginPath();  // ponta do balão apontando para o avatar
    const ponta = Math.max(x + 10, Math.min(x + largura - 10, cx));
    if (abaixo) {
      ctx.moveTo(ponta - 8, y); ctx.lineTo(ponta, y - 10); ctx.lineTo(ponta + 8, y);
    } else {
      ctx.moveTo(ponta - 8, y + altura); ctx.lineTo(ponta, y + altura + 10); ctx.lineTo(ponta + 8, y + altura);
    }
    ctx.fill();
    ctx.stroke();

    ctx.textAlign = "left";
    ctx.textBaseline = "top";
    ctx.fillStyle = CORES.sombra;
    ctx.font = `${fonte * 1.3}px sans-serif`;
    ctx.fillText(icone, x + margem, y + margem);
    todas.forEach((linha, k) => {
      ctx.font = `${linha.negrito ? "bold " : ""}${fonte}px "Courier New", monospace`;
      ctx.fillStyle = linha.cor;
      ctx.fillText(linha.texto, x + margem + recuo, y + margem + k * alturaLinha);
    });
    if (batida.ia) this._texto("IA", x + largura + 4, y, { tamanho: 8, alinhamento: "left", cor: "#8fd3ff", negrito: true });
  }

  _quebrar(texto, largura, negrito, fonte, maximo = 2) {
    const { ctx } = this;
    ctx.font = `${negrito ? "bold " : ""}${fonte}px "Courier New", monospace`;
    const linhas = [];
    let atual = "";
    for (const palavra of String(texto || "").split(/\s+/).filter(Boolean)) {
      const tentativa = atual ? `${atual} ${palavra}` : palavra;
      if (ctx.measureText(tentativa).width <= largura || !atual) {
        atual = tentativa;
      } else {
        linhas.push(atual);
        atual = palavra;
      }
    }
    if (atual) linhas.push(atual);
    if (linhas.length > maximo) {
      linhas.length = maximo;
      linhas[maximo - 1] = linhas[maximo - 1].replace(/\s*\S*$/, "") + " …";
    }
    return linhas;
  }

  _clique(evento) {
    if (!this.aoClicar) return;
    const caixa = this.tela.getBoundingClientRect();
    const bx = ((evento.clientX - caixa.left) / caixa.width) * this.planta.largura;
    const by = ((evento.clientY - caixa.top) / caixa.height) * this.planta.altura;
    const pessoa = this.pessoas.find((p) => bx >= p.x && bx < p.x + 1 && by >= p.y - 1 && by < p.y + 1);
    if (pessoa) this.aoClicar(pessoa.chave);
  }
}
