// Relógio do playback: posição na lista de batidas visíveis, tocar/pausar, passo, velocidade e acompanhamento
// (caso, processo ou pessoa; ver acompanhar.js).
import { filtrarBatidas } from "./acompanhar.js";

export const INTERVALO_BASE_MS = 700;

export class Reprodutor extends EventTarget {
  constructor() {
    super();
    this.batidas = [];
    this.visiveis = [];
    this.pos = -1;
    this.tocando = false;
    this.velocidade = 1;
    this.filtro = { modo: "", valor: "" };
    this.timer = null;
  }

  carregar(linha) {
    this.pausar();
    this.batidas = linha.batidas || [];
    this.pos = -1;
    this.filtrar(this.filtro, true);
  }

  get atual() {
    return this.visiveis[this.pos] || null;
  }

  // Ao trocar de entidade a posição recomeça do início dela; sem entidade, mantém o ponto atual da esteira.
  filtrar(filtro, recomecar = false) {
    const referencia = recomecar || !this.atual ? -1 : this.atual.i;
    this.filtro = { modo: (filtro && filtro.modo) || "", valor: (filtro && filtro.valor) || "" };
    this.visiveis = filtrarBatidas(this.batidas, this.filtro);
    if (referencia < 0) {
      this.pos = this.visiveis.length ? 0 : -1;
    } else {
      const indice = this.visiveis.findIndex((b) => b.i >= referencia);
      this.pos = indice >= 0 ? indice : this.visiveis.length - 1;
    }
    this._avisar("filtro");
  }

  irPara(pos) {
    if (!this.visiveis.length) return;
    this.pos = Math.max(0, Math.min(this.visiveis.length - 1, pos));
    this._avisar("posicao");
  }

  passo(delta) {
    this.irPara(this.pos + delta);
  }

  irParaBatida(i) {
    const indice = this.visiveis.findIndex((b) => b.i === i);
    if (indice >= 0) this.irPara(indice);
  }

  proximoDia() {
    const atual = this.atual;
    if (!atual) return;
    const indice = this.visiveis.findIndex((b, k) => k > this.pos && b.dia > atual.dia);
    this.irPara(indice >= 0 ? indice : this.visiveis.length - 1);
  }

  inicio() {
    this.irPara(0);
  }

  fim() {
    this.irPara(this.visiveis.length - 1);
  }

  tocar() {
    if (!this.visiveis.length) return;
    if (this.pos >= this.visiveis.length - 1) this.pos = 0;
    this.tocando = true;
    this._avisar("estado");
    this._agendar();
  }

  pausar() {
    this.tocando = false;
    clearTimeout(this.timer);
    this.timer = null;
    this._avisar("estado");
  }

  alternar() {
    if (this.tocando) this.pausar();
    else this.tocar();
  }

  definirVelocidade(valor) {
    this.velocidade = Number(valor) > 0 ? Number(valor) : 1;
    if (this.tocando) this._agendar();
  }

  _agendar() {
    clearTimeout(this.timer);
    if (!this.tocando) return;
    if (this.pos >= this.visiveis.length - 1) {
      this.pausar();
      return;
    }
    this.timer = setTimeout(() => {
      this.irPara(this.pos + 1);
      this._agendar();
    }, INTERVALO_BASE_MS / this.velocidade);
  }

  _avisar(motivo) {
    this.dispatchEvent(new CustomEvent("mudou", { detail: motivo }));
  }
}
