// Pixel-art desenhado em texto (static/sprites/sprites.json): cada letra é uma cor da paleta; "." é transparente.
// Letras de "variaveis" (cabelo, pele, roupa...) mudam por pessoa. As imagens são geradas uma vez, em memória.

const OLHOS = "#1a1423";
const OCULOS = "#5dade2";
const PRESETS = [
  { cabelo: "#3b2219", pele: "#f1c27d", roupa: "#5d6d7e", calca: "#2c3e50", acessorio: "#aab7b8" },
  { cabelo: "#1b1b1b", pele: "#c68642", roupa: "#7d3c98", calca: "#2c2c3c", acessorio: "#d2b4de" },
  { cabelo: "#d4a017", pele: "#ffdbac", roupa: "#2471a3", calca: "#1b2631", acessorio: "#85c1e9" },
  { cabelo: "#6e2c00", pele: "#8d5524", roupa: "#b03a2e", calca: "#212f3c", acessorio: "#f5b7b1" },
];

export class Sprites {
  constructor(dados) {
    this.dados = dados;
    this.tamanho = dados.tamanho || 16;
    this.cache = new Map();
  }

  static async carregar() {
    const resposta = await fetch("/static/sprites/sprites.json");
    if (!resposta.ok) throw new Error("sprites.json indisponível");
    return new Sprites(await resposta.json());
  }

  // Aparência estável para quem não está na planta: escolhida pelo nome.
  static aparenciaPadrao(chave) {
    let soma = 0;
    for (const letra of chave) soma = (soma * 31 + letra.charCodeAt(0)) >>> 0;
    return PRESETS[soma % PRESETS.length];
  }

  imagem(nome, aparencia = null) {
    const chave = nome + "|" + JSON.stringify(aparencia || {});
    if (this.cache.has(chave)) return this.cache.get(chave);
    const linhas = this.dados.sprites[nome];
    if (!linhas) return null;
    const cores = { ...this.dados.paleta };
    const ap = aparencia || {};
    const variaveis = this.dados.variaveis || {};
    for (const [letra, campo] of Object.entries(variaveis)) {
      cores[letra] = campo === "olhos" ? (ap.oculos ? OCULOS : OLHOS) : ap[campo] || "#888888";
    }
    const tela = document.createElement("canvas");
    tela.width = linhas[0].length;
    tela.height = linhas.length;
    const ctx = tela.getContext("2d");
    linhas.forEach((linha, y) => {
      [...linha].forEach((letra, x) => {
        if (letra === "." || !cores[letra]) return;
        ctx.fillStyle = cores[letra];
        ctx.fillRect(x, y, 1, 1);
      });
    });
    this.cache.set(chave, tela);
    return tela;
  }
}
