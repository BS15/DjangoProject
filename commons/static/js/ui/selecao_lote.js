/* ──────────────────────────────────────────────────────────────────────────
   SELEÇÃO EM LOTE (componente de listagem)

   Por grupo (atributo com o nome do grupo):
     [data-lote-mestre]   checkbox "selecionar todos" (fica indeterminado em seleção parcial)
     [data-lote-item]     checkbox de cada linha (value = id)
     [data-lote-contador] mostra quantos estão marcados
     [data-lote-acao]     botões habilitados só com seleção
     [data-lote-form]     formulário fora da tabela: recebe os ids como inputs ocultos
                          (nome em data-lote-nome) no elemento [data-lote-espelho];
                          data-lote-confirmar pede confirmação antes do envio.
   Funciona após trocas de HTML por HTMX (reavalia no evento htmx:afterSwap).
───────────────────────────────────────────────────────────────────────────── */
(function () {
  'use strict';

  var sel = function (atributo, grupo) {
    return Array.from(document.querySelectorAll('[' + atributo + '="' + grupo + '"]'));
  };

  var grupos = function () {
    var nomes = new Set();
    document.querySelectorAll('[data-lote-item],[data-lote-mestre],[data-lote-acao],[data-lote-form]').forEach(function (el) {
      ['data-lote-item', 'data-lote-mestre', 'data-lote-acao', 'data-lote-form'].forEach(function (a) {
        if (el.hasAttribute(a)) { nomes.add(el.getAttribute(a)); }
      });
    });
    return Array.from(nomes);
  };

  var atualizar = function (grupo) {
    var itens = sel('data-lote-item', grupo).filter(function (c) { return !c.disabled; });
    var marcados = itens.filter(function (c) { return c.checked; });

    sel('data-lote-mestre', grupo).forEach(function (m) {
      m.checked = itens.length > 0 && marcados.length === itens.length;
      m.indeterminate = marcados.length > 0 && marcados.length < itens.length;
      m.disabled = itens.length === 0;
    });
    sel('data-lote-contador', grupo).forEach(function (c) { c.textContent = String(marcados.length); });
    sel('data-lote-acao', grupo).forEach(function (b) { b.disabled = marcados.length === 0; });

    sel('data-lote-form', grupo).forEach(function (form) {
      var espelho = form.querySelector('[data-lote-espelho]');
      if (!espelho) { return; }
      var nome = form.getAttribute('data-lote-nome') || 'selecionados';
      espelho.replaceChildren.apply(espelho, marcados.map(function (c) {
        var input = document.createElement('input');
        input.type = 'hidden';
        input.name = nome;
        input.value = c.value;
        return input;
      }));
    });
  };

  document.addEventListener('change', function (e) {
    var alvo = e.target;
    if (alvo.hasAttribute && alvo.hasAttribute('data-lote-mestre')) {
      var grupo = alvo.getAttribute('data-lote-mestre');
      sel('data-lote-item', grupo).forEach(function (c) { if (!c.disabled) { c.checked = alvo.checked; } });
      atualizar(grupo);
    } else if (alvo.hasAttribute && alvo.hasAttribute('data-lote-item')) {
      atualizar(alvo.getAttribute('data-lote-item'));
    }
  });

  document.addEventListener('submit', function (e) {
    var form = e.target;
    var botao = e.submitter;
    var grupo = (form.getAttribute && form.getAttribute('data-lote-form'))
      || (botao && botao.getAttribute && botao.getAttribute('data-lote-acao'));
    if (!grupo) { return; }
    var mensagem = form.getAttribute('data-lote-confirmar') || (botao && botao.getAttribute('data-lote-confirmar'));
    if (mensagem && !window.confirm(mensagem)) {
      e.preventDefault();
    }
  });

  var iniciar = function () { grupos().forEach(atualizar); };
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', iniciar);
  } else {
    iniciar();
  }
  document.addEventListener('htmx:afterSwap', iniciar);
}());
