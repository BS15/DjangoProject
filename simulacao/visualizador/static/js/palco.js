// Palco: o escritório em Canvas. Pixel-art em resolução lógica (16 px por bloco), ampliado por fator inteiro;
// nomes e placas em texto nítido por cima. Nesta etapa: mesas, avatares parados (respiração leve), destaque de
// quem age e de quem recebe a pasta, balão com o ícone da categoria. O texto vem dos dados por fillText.
import { desenharFundo, posicaoDe } from "./mapa.js";
import { iconeDe } from "./hud.js";
import { Sprites } from "./sprites.js";

const ESCALA = 3;
const CORES = { ativo: "#ffd166", destino: "#6cb4ee", falha: "#ff6b6b", texto: "#f7f1e3", sombra: "#1a1423" };
const DESLOCAMENTO_PESSOA = 8; // a pessoa senta atrás da mesa: o corpo entra 8 px no bloco da mesa
const LUGARES = { mundo: "caixa_postal", arquivo: "arquivo", banco: "banco", receita: "receita", telefone: "telefone" };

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
    this.batida = null;
    this.desenhar();
  }

  mostrar(batida) {
    this.batida = batida;
    this.desenhar();
  }

  // Ponto (em blocos) onde fica cada ator: mesa da pessoa ou objeto do mundo.
  lugarDe(chave) {
    const pessoa = this.pessoas.find((p) => p.chave === chave);
    if (pessoa) return { x: pessoa.x, y: pessoa.y, pessoa };
    const objeto = (this.planta.objetos || {})[LUGARES[chave]];
    return objeto ? { x: objeto.x, y: objeto.y } : null;
  }

  _laco(tempo) {
    const quadro = this.reduzido ? 0 : Math.floor(tempo / 600) % 2;
    if (quadro !== this.quadro) {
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

    // Pessoas atrás das mesas, de cima para baixo.
    for (const pessoa of this.pessoas) {
      const ativa = pessoa.chave === ator;
      const sprite = this.sprites.imagem(this.quadro && ativa ? "pessoa_b" : "pessoa", pessoa.aparencia);
      const mesa = this.sprites.imagem(ativa ? "mesa_ativa" : "mesa");
      const px = pessoa.x * bloco;
      const py = pessoa.y * bloco;
      if (sprite) ctx.drawImage(sprite, px * S, (py - bloco + DESLOCAMENTO_PESSOA) * S, bloco * S, bloco * S);
      if (mesa) ctx.drawImage(mesa, px * S, py * S, bloco * S, bloco * S);
    }

    this._rotulos();
    if (b) this._balao(b);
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

  _balao(batida) {
    const lugar = this.lugarDe(batida.ator) || this.lugarDe(batida.para);
    if (!lugar) return;
    const { ctx } = this;
    const S = ESCALA * this.bloco;
    const cx = (lugar.x + 0.5) * S;
    const topo = (lugar.y - (lugar.pessoa ? 1 : 0)) * S - 8;
    const largura = 22 * ESCALA;
    const altura = 18 * ESCALA;
    const x = cx - largura / 2;
    const y = topo - altura;
    ctx.fillStyle = batida.ok === false ? "#ffe0e0" : "#fffdf5";
    ctx.strokeStyle = CORES.sombra;
    ctx.lineWidth = ESCALA;
    ctx.beginPath();
    ctx.rect(x, y, largura, altura);
    ctx.moveTo(cx - 6, y + altura);
    ctx.lineTo(cx, y + altura + 8);
    ctx.lineTo(cx + 6, y + altura);
    ctx.fill();
    ctx.stroke();
    ctx.fillStyle = "#1a1423";
    ctx.font = `${12 * ESCALA}px sans-serif`;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(iconeDe(batida), cx, y + altura / 2 + 2);
    if (batida.ia) this._texto("IA", x + largura + 4, y, { tamanho: 8, alinhamento: "left", cor: "#8fd3ff", negrito: true });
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
