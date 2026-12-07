/* ──────────────────────────────────────────────────────────────────────────
   MINIATURAS DE DOCUMENTOS (1ª página do PDF ou a própria imagem)

   Marcação:  <span class="doc-miniatura" data-miniatura
                    data-miniatura-url="/documentos/secure/..." data-miniatura-nome="nota.pdf"></span>

   * Renderizadas só quando entram na tela (IntersectionObserver), uma por vez.
   * pdf.js (commons/static/vendor/pdfjs) é importado sob demanda; os caminhos vêm de
     data-pdfjs / data-pdfjs-worker na tag <script> deste arquivo.
   * Arquivo ainda não enviado: Miniaturas.deArquivo(el, file) usa um blob local
     (liberado ao trocar o arquivo). Miniaturas.limpar(el) volta ao ícone.
   * No editor, clicar na miniatura aciona o botão de pré-visualização da mesma linha.
   * Falha ou tipo sem miniatura: fica o ícone do tipo de arquivo.
───────────────────────────────────────────────────────────────────────────── */
(function () {
  'use strict';
  if (window.Miniaturas) { return; }

  var script = document.currentScript;
  var PDFJS_URL = script && script.getAttribute('data-pdfjs');
  var WORKER_URL = script && script.getAttribute('data-pdfjs-worker');
  var LARGURA = 40;
  var ALTURA = 52;
  var IMAGENS = ['jpg', 'jpeg', 'png', 'gif', 'webp'];

  var pdfjsPromessa = null;
  var fila = Promise.resolve();

  var extensao = function (nome) {
    var limpo = (nome || '').split('?')[0].split('#')[0];
    var partes = limpo.split('.');
    return partes.length > 1 ? partes.pop().toLowerCase() : '';
  };

  var icone = function (el, classe) {
    el.replaceChildren();
    var i = document.createElement('i');
    i.className = 'bi ' + classe;
    i.setAttribute('aria-hidden', 'true');
    el.appendChild(i);
    el.setAttribute('data-miniatura-estado', 'icone');
  };

  var iconePorExtensao = function (ext) {
    if (ext === 'pdf') { return 'bi-file-earmark-pdf text-danger'; }
    if (IMAGENS.indexOf(ext) >= 0) { return 'bi-file-earmark-image text-primary'; }
    return 'bi-file-earmark text-secondary';
  };

  var carregarPdfjs = function () {
    if (!PDFJS_URL) { return Promise.reject(new Error('pdf.js não configurado')); }
    if (!pdfjsPromessa) {
      pdfjsPromessa = import(PDFJS_URL).then(function (lib) {
        lib.GlobalWorkerOptions.workerSrc = WORKER_URL;
        return lib;
      });
    }
    return pdfjsPromessa;
  };

  var renderizarPdf = function (el, url) {
    return carregarPdfjs().then(function (lib) {
      var tarefa = lib.getDocument({ url: url, withCredentials: true, disableAutoFetch: true, disableStream: true });
      return tarefa.promise.then(function (pdf) {
        return pdf.getPage(1).then(function (pagina) {
          var base = pagina.getViewport({ scale: 1 });
          var escala = Math.min(LARGURA / base.width, ALTURA / base.height) * (window.devicePixelRatio || 1);
          var viewport = pagina.getViewport({ scale: escala });
          var canvas = document.createElement('canvas');
          canvas.width = Math.ceil(viewport.width);
          canvas.height = Math.ceil(viewport.height);
          return pagina.render({ canvas: canvas, canvasContext: canvas.getContext('2d'), viewport: viewport })
            .promise.then(function () {
              el.replaceChildren(canvas);
              el.setAttribute('data-miniatura-estado', 'pdf');
              el.setAttribute('data-miniatura-paginas', String(pdf.numPages));
              el.title = (el.getAttribute('data-miniatura-nome') || '') + ' — ' + pdf.numPages + ' página(s)';
            });
        }).finally(function () { tarefa.destroy(); });
      });
    });
  };

  var renderizarImagem = function (el, url) {
    return new Promise(function (resolve, reject) {
      var img = new Image();
      img.alt = '';
      img.onload = function () {
        el.replaceChildren(img);
        el.setAttribute('data-miniatura-estado', 'imagem');
        resolve();
      };
      img.onerror = reject;
      img.src = url;
    });
  };

  var renderizar = function (el) {
    var url = el.getAttribute('data-miniatura-url');
    var ext = extensao(el.getAttribute('data-miniatura-nome') || url);
    icone(el, iconePorExtensao(ext));
    if (!url) { return Promise.resolve(); }
    var token = String(Date.now()) + Math.random();
    el.setAttribute('data-miniatura-token', token);
    var tarefa = function () {
      if (el.getAttribute('data-miniatura-token') !== token) { return null; }  // trocado nesse meio-tempo
      var promessa = ext === 'pdf' ? renderizarPdf(el, url)
        : (IMAGENS.indexOf(ext) >= 0 ? renderizarImagem(el, url) : null);
      return promessa && promessa.catch(function () {
        icone(el, iconePorExtensao(ext));
        el.setAttribute('data-miniatura-estado', 'erro');
      });
    };
    fila = fila.then(tarefa, tarefa);
    return fila;
  };

  var observador = 'IntersectionObserver' in window ? new IntersectionObserver(function (entradas) {
    entradas.forEach(function (entrada) {
      if (entrada.isIntersecting) {
        observador.unobserve(entrada.target);
        renderizar(entrada.target);
      }
    });
  }, { rootMargin: '200px' }) : null;

  var observar = function (el) {
    if (el.hasAttribute('data-miniatura-iniciada')) { return; }
    el.setAttribute('data-miniatura-iniciada', '');
    icone(el, iconePorExtensao(extensao(el.getAttribute('data-miniatura-nome') || el.getAttribute('data-miniatura-url'))));
    if (observador) { observador.observe(el); } else { renderizar(el); }
  };

  var liberarBlob = function (el) {
    var url = el.getAttribute('data-miniatura-url') || '';
    if (url.indexOf('blob:') === 0) { URL.revokeObjectURL(url); }
  };

  window.Miniaturas = {
    iniciar: function (raiz) {
      (raiz || document).querySelectorAll('[data-miniatura]').forEach(observar);
    },
    deArquivo: function (el, arquivo) {
      if (!el) { return null; }
      liberarBlob(el);
      if (!arquivo) { return window.Miniaturas.limpar(el); }
      el.setAttribute('data-miniatura-url', URL.createObjectURL(arquivo));
      el.setAttribute('data-miniatura-nome', arquivo.name || '');
      el.setAttribute('data-miniatura-iniciada', '');
      return renderizar(el);
    },
    limpar: function (el) {
      if (!el) { return null; }
      liberarBlob(el);
      el.setAttribute('data-miniatura-url', '');
      el.setAttribute('data-miniatura-nome', '');
      el.removeAttribute('data-miniatura-token');
      icone(el, 'bi-file-earmark text-secondary');
      return null;
    }
  };

  document.addEventListener('click', function (e) {
    var el = e.target.closest && e.target.closest('[data-miniatura]');
    if (!el) { return; }
    // Só no editor: nas listas de leitura a própria linha já abre a pré-visualização.
    var linha = el.closest('.document-row');
    var botao = linha && linha.querySelector('.doc-preview-btn:not(.d-none)');
    if (botao && botao !== el) { botao.click(); }
  });

  var iniciar = function () { window.Miniaturas.iniciar(document); };
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', iniciar);
  } else {
    iniciar();
  }
  document.addEventListener('htmx:afterSwap', function (e) { window.Miniaturas.iniciar(e.target); });
}());
