// Planta (planta.json) → fundo do escritório: pisos, paredes, portas, objetos e decoração, desenhados uma vez.

const PISOS = {
  grama: ["#5a8f3c", "#4f8234", "#679c45"],
  carpete_vinho: ["#6d2e3f", "#783648", "#632838"],
  carpete_azul: ["#2e4a6d", "#355479", "#284263"],
  carpete_verde: ["#3c6b4f", "#447657", "#356148"],
  ladrilho: ["#d8d2c4", "#c4bdae"],
  madeira: ["#a9784f", "#9a6b45", "#b38459"],
  corredor: ["#cfc6b0", "#c2b9a3"],
};
const PAREDE = "#3b3346";
const ESPESSURA = 3;

function piso(ctx, tipo, x, y, bloco) {
  const cores = PISOS[tipo] || PISOS.corredor;
  const px = x * bloco;
  const py = y * bloco;
  ctx.fillStyle = cores[0];
  ctx.fillRect(px, py, bloco, bloco);
  if (tipo === "madeira") {
    ctx.fillStyle = cores[1];
    for (let k = 0; k < bloco; k += 4) ctx.fillRect(px, py + k + 3, bloco, 1);
    ctx.fillStyle = cores[2];
    ctx.fillRect(px + ((x * 7 + y * 3) % bloco), py + ((y % 4) * 4), 1, 3);
  } else if (tipo === "ladrilho" || tipo === "corredor") {
    ctx.fillStyle = cores[1];
    ctx.fillRect(px, py, bloco, 1);
    ctx.fillRect(px, py, 1, bloco);
  } else {
    // carpete e grama: pontilhado fixo (mesma semente, mesmo desenho)
    for (let k = 0; k < 6; k += 1) {
      const sx = (x * 13 + y * 7 + k * 5) % bloco;
      const sy = (x * 5 + y * 11 + k * 3) % bloco;
      ctx.fillStyle = cores[1 + (k % 2)];
      ctx.fillRect(px + sx, py + sy, 1, 1);
    }
  }
}

export function posicaoDe(planta, mesaId) {
  if (planta.mesas && planta.mesas[mesaId]) return planta.mesas[mesaId];
  const numero = /^avulsa(\d+)$/.exec(mesaId || "");
  const avulsas = planta.avulsas || [];
  if (numero && avulsas.length) {
    const [x, y] = avulsas[(Number(numero[1]) - 1) % avulsas.length];
    return { x, y, zona: "avulsa" };
  }
  return null;
}

export function desenharFundo(planta, sprites) {
  const bloco = planta.bloco || 16;
  const largura = planta.largura * bloco;
  const altura = planta.altura * bloco;
  const tela = document.createElement("canvas");
  tela.width = largura;
  tela.height = altura;
  const ctx = tela.getContext("2d");
  const zonas = planta.zonas || {};
  const pisos = planta.pisos || {};

  // Prédio inteiro (corredores) e depois cada zona com o seu piso.
  for (let y = 0; y < planta.altura; y += 1) {
    for (let x = 0; x < planta.largura; x += 1) piso(ctx, "corredor", x, y, bloco);
  }
  for (const [id, zona] of Object.entries(zonas)) {
    const [zx, zy, zw, zh] = zona.retangulo;
    for (let y = zy; y < zy + zh; y += 1) {
      for (let x = zx; x < zx + zw; x += 1) piso(ctx, pisos[id] || "corredor", x, y, bloco);
    }
  }
  // Calçada entre o mundo externo e a porta da recepção.
  const externo = zonas.mundo_externo;
  if (externo) {
    const [ex, , ew] = externo.retangulo;
    ctx.fillStyle = "#b8b2a3";
    ctx.fillRect((ex + 6) * bloco, 7 * bloco, (ew - 6) * bloco, 2 * bloco);
    ctx.fillRect((ex + 6) * bloco, 0, 2 * bloco, planta.altura * bloco);
  }
  // Paredes: contorno de cada zona interna; o mundo externo fica sem parede.
  ctx.fillStyle = PAREDE;
  for (const [id, zona] of Object.entries(zonas)) {
    if (id === "mundo_externo") continue;
    const [zx, zy, zw, zh] = zona.retangulo.map((v) => v * bloco);
    ctx.fillRect(zx, zy, zw, ESPESSURA);
    ctx.fillRect(zx, zy + zh - ESPESSURA, zw, ESPESSURA);
    ctx.fillRect(zx, zy, ESPESSURA, zh);
    ctx.fillRect(zx + zw - ESPESSURA, zy, ESPESSURA, zh);
  }
  // Portas: abrem a parede (horizontal quando a altura é 0, vertical quando a largura é 0).
  ctx.fillStyle = PISOS.corredor[0];
  for (const [x, y, w, h] of planta.portas || []) {
    if (h === 0) ctx.fillRect(x * bloco, y * bloco - ESPESSURA, w * bloco, ESPESSURA * 2);
    else ctx.fillRect(x * bloco - ESPESSURA, y * bloco, ESPESSURA * 2, h * bloco);
  }
  for (const item of planta.decoracao || []) {
    const imagem = sprites.imagem(item.sprite);
    if (imagem) ctx.drawImage(imagem, item.x * bloco, item.y * bloco);
  }
  for (const [nome, objeto] of Object.entries(planta.objetos || {})) {
    const imagem = sprites.imagem(nome);
    if (imagem) ctx.drawImage(imagem, objeto.x * bloco, objeto.y * bloco);
  }
  return tela;
}
