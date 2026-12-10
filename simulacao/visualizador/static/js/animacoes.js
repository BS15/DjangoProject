// Animações do palco: uma função por categoria (PLANO.md, seção 3.2) e o estado das pastas sobre as mesas.
// Cada função recebe o palco, a batida e o progresso t (0 → 1) e desenha por cima do escritório. No modo
// reduzido o palco chama só com t = 1: nada se desloca, fica o quadro final (pasta no destino, carimbo, moeda).
// Coordenadas em pixels lógicos (16 por bloco); o palco multiplica pela escala.

export const CATEGORIAS = ["correio", "digitar", "anexar", "carimbar", "dinheiro", "encaminhar", "recusa", "conversa"];

// Ações de dinheiro que vão para a Receita (guias, Reinf) em vez do Banco.
const PARA_RECEITA = new Set(["confirmar_recolhimento", "registrar_recolhimento", "agrupar_retencoes",
  "gerar_lote_reinf", "transmitir_reinf"]);
const SEM_SAIDA = new Set(["empenhar"]); // empenho reserva o valor: a moeda fica na mesa (cofrinho)
const NPC = { cabelo: "#5b5b5b", pele: "#e0ac69", roupa: "#16a085", calca: "#34495e", acessorio: "#d5dbdb" };

const suave = (t) => (t < 0.5 ? 2 * t * t : 1 - (-2 * t + 2) ** 2 / 2);
const entre = (t, a, b) => Math.max(0, Math.min(1, (t - a) / (b - a)));

// Onde está cada pasta (item) depois da batida "ate": com quem, de que caso, e se ficou travada.
// A pasta anda para quem age a seguir (batida.entrega) ou fica com quem agiu; no estado final, vai ao Arquivo.
export function posicoesDasPastas(batidas, ate) {
  const pastas = new Map();
  for (const b of batidas) {
    if (b.i > ate) break;
    if (b.tipo === "acao" && b.ref) {
      const anterior = pastas.get(b.ref) || {};
      pastas.set(b.ref, { ...anterior, ref: b.ref, caso: b.caso, com: b.entrega ? b.entrega.para : b.ator });
    } else if (b.tipo === "travado" && b.ref && pastas.has(b.ref)) {
      pastas.get(b.ref).travada = true;
    }
  }
  return pastas;
}

// A pasta que está em trânsito nesta batida (sai de um lugar e chega a outro).
export function pastaEmTransito(batida) {
  if (!batida || batida.tipo !== "acao" || !batida.ref || !batida.entrega) return null;
  const { de, para } = batida.entrega;
  return de && para && de !== para ? { ref: batida.ref, de, para } : null;
}

// Quanto o avatar de quem age se desloca (balançar a cabeça na recusa); some no fim e no modo reduzido.
export function deslocamentoDoAtor(batida, t) {
  if (!batida || batida.categoria !== "recusa") return 0;
  return Math.round(Math.sin(t * Math.PI * 8) * 2 * (1 - t));
}

function caminho(palco, de, para, t, { altura = 10, via = null } = {}) {
  const a = palco.centroDe(de);
  const b = palco.centroDe(para);
  if (!a || !b) return null;
  let origem = a;
  let destino = b;
  let k = suave(t);
  if (via) {
    const meio = palco.centroDe(via);
    if (meio) {
      if (k < 0.5) { destino = meio; k *= 2; } else { origem = meio; k = (k - 0.5) * 2; }
    }
  }
  return { x: origem.x + (destino.x - origem.x) * k, y: origem.y + (destino.y - origem.y) * k - Math.sin(k * Math.PI) * altura };
}

function pasta(palco, batida, t) {
  const transito = pastaEmTransito(batida);
  if (!transito || !palco.mostraCaso(batida.caso)) return;
  const ponto = caminho(palco, transito.de, transito.para, entre(t, 0.35, 1));
  if (ponto) palco.sprite("pasta", ponto.x - 8, ponto.y - 10);
}

function envelope(palco, x, y, cor = "#f4f1e6") {
  palco.retangulo(x - 4, y - 3, 8, 6, cor, "#1a1423");
  palco.linha([[x - 4, y - 3], [x, y], [x + 4, y - 3]], "#1a1423");
}

function moeda(palco, x, y) {
  palco.circulo(x, y, 2.5, "#f2c14e", "#1a1423");
}

export const ANIMACOES = {
  // Envelope (e-mail), pacote (protocolo, passa pelo Balcão) ou tela (sistema) sai da Caixa Postal até a mesa.
  correio(palco, batida, t) {
    if (!palco.mostraCaso(batida.caso)) return;
    const via = batida.subtipo === "protocolo" ? "balcao" : null;
    const ponto = caminho(palco, "mundo", batida.para || batida.ator, t, { altura: 6, via });
    if (!ponto) return;
    if (batida.subtipo === "protocolo") palco.retangulo(ponto.x - 4, ponto.y - 4, 8, 7, "#b9835a", "#1a1423");
    else if (batida.subtipo === "sistema") palco.retangulo(ponto.x - 4, ponto.y - 3, 8, 6, "#8fd3ff", "#1a1423");
    else if (batida.subtipo === "evento") envelope(palco, ponto.x, ponto.y, "#ffe28a");
    else envelope(palco, ponto.x, ponto.y);
  },

  // Monitor piscando e teclas subindo sobre a mesa.
  digitar(palco, batida, t) {
    const c = palco.centroDe(batida.ator);
    if (!c) return;
    const aceso = t >= 1 || Math.floor(t * 10) % 2 === 0;
    palco.retangulo(c.x - 3, c.y - 2, 6, 4, aceso ? "#8fd3ff" : "#3d6e8f", "#1a1423");
    if (t < 1) for (let k = 0; k < 3; k += 1) {
      const fase = (t * 3 + k / 3) % 1;
      palco.retangulo(c.x - 6 + k * 5, c.y - 4 - fase * 8, 2, 2, "#f4f1e6");
    }
    pasta(palco, batida, t);
  },

  // Folha voa de cima e entra na pasta; clipe no fim.
  anexar(palco, batida, t) {
    const c = palco.centroDe(batida.ator);
    if (!c) return;
    const k = suave(entre(t, 0, 0.6));
    if (k < 1) palco.retangulo(c.x - 3 + (1 - k) * 12, c.y - 4 - (1 - k) * 18, 6, 7, "#f4f1e6", "#1a1423");
    else palco.linha([[c.x + 4, c.y - 6], [c.x + 4, c.y - 2], [c.x + 6, c.y - 2], [c.x + 6, c.y - 5]], "#a9afbb");
    pasta(palco, batida, t);
  },

  // Carimbo desce e deixa o visto verde na pasta.
  carimbar(palco, batida, t) {
    const c = palco.centroDe(batida.ator);
    if (!c) return;
    const k = entre(t, 0, 0.45);
    const altura = Math.abs(Math.cos(k * Math.PI * 1.5)) * 10 * (1 - k);
    if (t < 0.45) palco.retangulo(c.x - 3, c.y - 10 - altura, 6, 6, "#7a3b2e", "#1a1423");
    if (t >= 0.3) palco.linha([[c.x - 3, c.y - 3], [c.x - 1, c.y - 1], [c.x + 3, c.y - 6]], "#3e8e41", 2);
    pasta(palco, batida, t);
  },

  // Moeda vai da mesa ao Banco (ou à Receita); no empenho, fica pulando na mesa (valor reservado).
  dinheiro(palco, batida, t) {
    const c = palco.centroDe(batida.ator);
    if (!c) return;
    if (SEM_SAIDA.has(batida.acao) || batida.ok === false) {
      moeda(palco, c.x + 5, c.y - 6 - Math.abs(Math.sin(t * Math.PI * 3)) * 5 * (1 - t));
    } else {
      const ponto = caminho(palco, batida.ator, PARA_RECEITA.has(batida.acao) ? "receita" : "banco", entre(t, 0, 0.7),
        { altura: 16 });
      if (ponto) moeda(palco, ponto.x, ponto.y);
    }
    pasta(palco, batida, t);
  },

  // Pasta anda até a próxima mesa (ou ao Arquivo); o movimento é o mesmo de todas as categorias.
  encaminhar(palco, batida, t) {
    if (batida.acao === "transmitir_reinf") {
      const ponto = caminho(palco, batida.ator, "receita", t, { altura: 12 });
      if (ponto) palco.retangulo(ponto.x - 3, ponto.y - 2, 6, 4, "#8fd3ff", "#1a1423");
    }
    pasta(palco, batida, t);
  },

  // Recusa: avatar balança (deslocamentoDoAtor) e um X vermelho; bug: fumaça no monitor e ⚠ piscando.
  recusa(palco, batida, t) {
    const c = palco.centroDe(batida.ator);
    if (!c) return;
    if (batida.subtipo === "bug") {
      for (let k = 0; k < 3; k += 1) {
        const fase = (t * 1.5 + k / 3) % 1;
        palco.circulo(c.x - 2 + k * 2, c.y - 6 - fase * 14, 1.5 + fase * 2, `rgba(120,120,120,${0.8 - fase * 0.6})`);
      }
      if (palco.quadro === 0 || t >= 1) palco.texto("⚠", c.x + 8, c.y - 12, { cor: "#ffd166", tamanho: 12 });
    } else {
      palco.linha([[c.x + 4, c.y - 10], [c.x + 10, c.y - 4]], "#c0392b", 2);
      palco.linha([[c.x + 10, c.y - 10], [c.x + 4, c.y - 4]], "#c0392b", 2);
    }
    pasta(palco, batida, t);
  },

  // Telefone toca e o credor aparece no Mundo Externo; agente Claude pensando ("…"); observação/aviso ("!" "?");
  // item travado (cadeado e Zzz sobre a pasta parada); fim da rodada (placar, desenhado pelo palco).
  conversa(palco, batida, t) {
    const sub = batida.subtipo;
    if (sub === "telefone") {
      const fone = palco.centroDe("telefone");
      if (fone) {
        const tremor = t < 1 ? Math.round(Math.sin(t * Math.PI * 16)) : 0;
        palco.sprite("telefone", fone.x - 8 + tremor, fone.y - 4);
        palco.sprite("pessoa", fone.x + 10, fone.y - 8, NPC);
        palco.texto("☎", fone.x, fone.y - 16 - (t < 1 ? Math.abs(Math.sin(t * Math.PI * 4)) * 3 : 0),
          { cor: "#ffd166", tamanho: 10 });
      }
      return;
    }
    const c = palco.centroDe(batida.ator);
    if (sub === "travado") {
      const lugar = palco.centroDaPasta(batida.ref) || c;
      if (!lugar) return;
      palco.texto("🔒", lugar.x + 4, lugar.y - 14, { tamanho: 10 });
      for (let k = 0; k < 3; k += 1) {
        const fase = ((t >= 1 ? 0.5 : t) + k / 3) % 1;
        palco.texto("z", lugar.x + 6 + fase * 8, lugar.y - 14 - fase * 12, { cor: "#8fd3ff", tamanho: 6 + k * 2 });
      }
      return;
    }
    if (!c) return;
    if (batida.tipo === "conversa") {
      const pontos = t >= 1 ? 3 : 1 + (Math.floor(t * 9) % 3);
      palco.texto("•".repeat(pontos), c.x, c.y - 26, { cor: "#8fd3ff", tamanho: 10 });
    } else if (["observacao", "aviso", "pergunta"].includes(sub)) {
      const salto = t < 1 ? Math.abs(Math.sin(t * Math.PI * 3)) * 4 : 0;
      palco.texto(sub === "pergunta" ? "?" : "!", c.x + 9, c.y - 26 - salto, { cor: "#ffd166", tamanho: 12 });
    }
  },
};

export function animar(palco, batida, t) {
  const funcao = ANIMACOES[batida.categoria];
  if (funcao) funcao(palco, batida, t);
  else pasta(palco, batida, t);
}
