// Vista de leitura: registro formal, em texto corrido, das batidas visíveis (a rodada inteira ou a entidade
// acompanhada). Uma entrada por ato, agrupadas por dia, numeradas; conversas internas dos agentes ficam de fora.
// Módulo puro (sem DOM), testado no Node; a tela monta os elementos a partir daqui com textContent.
import { ficha, rotuloDoRef } from "./acompanhar.js";

const TIPOS_OMITIDOS = new Set(["conversa", "conversa_fim"]);
const LUGARES = { mundo: "Mundo Externo", arquivo: "Arquivo" };

export function dataCurta(dia) {
  const [ano, mes, d] = String(dia || "").split("-");
  return ano && mes && d ? `${d}/${mes}/${ano}` : String(dia || "");
}

function legivel(codigo) {
  const texto = String(codigo || "").replaceAll("_", " ");
  return texto.charAt(0).toUpperCase() + texto.slice(1);
}

function pessoaDe(linha, chave) {
  if (LUGARES[chave]) return { nome: LUGARES[chave], cargo: "" };
  const pessoa = (linha.elenco || []).find((p) => p.chave === chave);
  return pessoa ? { nome: pessoa.nome || chave, cargo: pessoa.cargo || "" } : { nome: chave || "", cargo: "" };
}

function comPonto(texto) {
  const t = String(texto || "").trim();
  return !t || /[.!?:]$/.test(t) ? t : t + ".";
}

// Corpo de uma entrada: frases curtas, na ordem resultado, estado, encaminhamento.
// "estados" guarda o último estado visto de cada item: o estado só aparece quando muda.
function frases(linha, b, estados) {
  const n = b.narrativa;
  const d = b.detalhe || {};
  if (b.tipo === "acao") {
    // O novo estado sai do resultado ("… com sucesso → A PAGAR") e vai para a linha "Estado".
    const resultado = n ? n.resultado.replace(/ → [^→]+$/, (fim) => (fim === fim.toUpperCase() ? "" : fim)) : b.titulo;
    const linhas = [comPonto(resultado)];
    const anterior = estados.get(b.ref) || b.estado_antes;
    if (b.estado_depois && b.estado_depois !== anterior) {
      linhas.push(`Estado: ${anterior ? legivel(anterior) + " → " : ""}${legivel(b.estado_depois)}.`);
    }
    if (b.estado_depois) estados.set(b.ref, b.estado_depois);
    if (n && n.encaminhamento) linhas.push(`Encaminhamento: ${comPonto(n.encaminhamento.charAt(0).toLowerCase() + n.encaminhamento.slice(1))}`);
    if (d.observacao) linhas.push(`Observação: ${comPonto(d.observacao)}`);
    return linhas;
  }
  if (b.tipo === "chegada" || b.tipo === "evento") {
    const linhas = [comPonto(n ? n.fazendo : b.titulo)];
    if (n && n.resultado) linhas.push(`Conteúdo: ${comPonto(n.resultado)}`);
    if (b.para) linhas.push(`Recebido por ${pessoaDe(linha, b.para).nome}.`);
    return linhas;
  }
  if (b.tipo === "achado") return [`${legivel(d.tipo) || "Observação"}: ${comPonto(d.descricao || b.titulo)}`];
  if (b.tipo === "travado") {
    const saida = (d.saidas || []).find((s) => (s.quem_pode || []).length) || (d.saidas || [])[0];
    const linhas = [`Item parado em ${legivel(d.rotulo || d.estado) || "estado sem saída"}.`];
    if (saida) {
      const bloqueios = (saida.bloqueios || []).join("; ");
      linhas.push(`Próximo passo previsto: ${saida.transicao}, por ${(saida.quem_pode || []).join(", ") || "ninguém"}` +
        (bloqueios ? `; bloqueio: ${bloqueios}.` : "."));
    }
    for (const falha of d.ultimas_falhas || []) linhas.push(`Falha recente: ${comPonto(falha)}`);
    return linhas;
  }
  if (b.tipo === "parada") return [`Encerramento da rodada${d.motivo_parada ? ": " + comPonto(d.motivo_parada) : "."}`];
  return [comPonto(b.titulo)];
}

function cabecalho(linha, b) {
  const chave = b.ator === "mundo" ? "mundo" : b.ator;
  const { nome, cargo } = pessoaDe(linha, chave);
  const autor = chave ? (cargo ? `${nome}, ${cargo}` : nome) : "Mesa de tramitação";
  const referencia = [b.caso, b.ref ? rotuloDoRef(b.ref) : ""].filter(Boolean).join(" · ");
  return { autor: autor + (b.ia ? " (agente de IA)" : ""), referencia, falha: b.ok === false };
}

// Registro completo: título, linhas de identificação, dias com entradas numeradas.
export function registro(linha, visiveis, filtro) {
  const dadosFicha = ficha(linha, filtro, visiveis);
  const rodada = linha.rodada || {};
  const titulo = dadosFicha ? `Registro de tramitação · ${dadosFicha.titulo}` : "Registro de tramitação · rodada completa";
  const identificacao = [["Rodada", rodada.nome || rodada.id || "—"]];
  if (dadosFicha) identificacao.push(...dadosFicha.linhas, ...(dadosFicha.trajeto || []));
  const dias = [];
  let numero = 0;
  const estados = new Map();
  for (const b of visiveis) {
    if (TIPOS_OMITIDOS.has(b.tipo)) continue;
    numero += 1;
    if (!dias.length || dias[dias.length - 1].dia !== b.dia) dias.push({ dia: b.dia, data: dataCurta(b.dia), entradas: [] });
    dias[dias.length - 1].entradas.push({ i: b.i, numero, ...cabecalho(linha, b), frases: frases(linha, b, estados) });
  }
  return { titulo, identificacao, dias, total: numero };
}

// O mesmo registro em texto simples, para baixar ou copiar.
export function registroEmTexto(reg) {
  const saida = [reg.titulo, "=".repeat(reg.titulo.length), ""];
  for (const [rotulo, valor] of reg.identificacao) saida.push(`${rotulo}: ${valor}`);
  saida.push(`Atos registrados: ${reg.total}`, "");
  for (const dia of reg.dias) {
    saida.push(dia.data, "-".repeat(dia.data.length));
    for (const e of dia.entradas) {
      saida.push(`${e.numero}. ${e.autor}${e.referencia ? " · " + e.referencia : ""}${e.falha ? " · FALHA" : ""}`);
      for (const frase of e.frases) saida.push(`   ${frase}`);
    }
    saida.push("");
  }
  return saida.join("\n");
}
