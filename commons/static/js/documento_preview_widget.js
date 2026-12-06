/* ──────────────────────────────────────────────────────────────────────────
   VISUALIZADOR DE DOCUMENTOS (CANON)

   Liga botões `.doc-preview-btn[data-doc-prefix=<prefixo>]` ao widget
   `#document-preview-widget-<prefixo>` (partial `_documento_preview_widget.html`).

   - Clique no botão ou na linha `[data-doc-row]` abre o documento no painel.
   - Com o foco numa lista `[data-doc-lista=<prefixo>]`, ↑/↓ passam ao anterior/próximo.
   - Idempotente: o arquivo pode ser carregado mais de uma vez e
     `DocumentoPreviewWidget.iniciar(prefixo)` só liga cada prefixo uma vez.
───────────────────────────────────────────────────────────────────────────── */
(function () {
  'use strict';

  if (window.DocumentoPreviewWidget) {
    return;
  }

  const EXTENSOES_VISUALIZAVEIS = ['pdf', 'png', 'jpg', 'jpeg', 'gif', 'bmp', 'webp', 'svg'];
  const instancias = {};

  class DocumentoPreviewWidget {
    constructor(prefix) {
      this.prefix = prefix;
      this.widget = document.getElementById(`document-preview-widget-${prefix}`);
      this.iframe = document.getElementById(`document-preview-iframe-${prefix}`);
      this.placeholder = document.getElementById(`document-preview-placeholder-${prefix}`);
      this.openLink = document.getElementById(`document-preview-open-${prefix}`);
      this.unsupportedMessage = (this.widget && this.widget.dataset && this.widget.dataset.unsupportedMessage)
        || 'Arquivo não suportado para pré-visualização.';
      this.activeBtn = null;

      if (!this.widget || !this.iframe || !this.placeholder || !this.openLink) {
        console.warn(`DocumentoPreviewWidget(${prefix}): elementos obrigatórios não encontrados.`);
        return;
      }

      instancias[prefix] = this;
      this.bindEvents();
      this.selectFirstAvailable();
    }

    static iniciar(prefix) {
      return instancias[prefix] || new DocumentoPreviewWidget(prefix);
    }

    buttons() {
      return Array.from(document.querySelectorAll(`.doc-preview-btn[data-doc-prefix="${this.prefix}"]`))
        .filter((btn) => !!(btn.dataset.docUrl || btn.dataset.docLocalUrl));
    }

    bindEvents() {
      document.addEventListener('click', (event) => {
        const btn = event.target.closest(`.doc-preview-btn[data-doc-prefix="${this.prefix}"]`);
        if (btn) {
          event.preventDefault();
          this.previewButton(btn);
          return;
        }
        // Clique na linha (fora de links e botões) equivale ao botão de pré-visualizar.
        const row = event.target.closest(`[data-doc-row][data-doc-prefix="${this.prefix}"]`);
        if (row && !event.target.closest('a, button, input, select, label')) {
          const rowBtn = row.querySelector('.doc-preview-btn');
          if (rowBtn) {
            this.previewButton(rowBtn);
          }
        }
      });

      document.addEventListener('keydown', (event) => {
        if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp') {
          return;
        }
        if (!event.target.closest || !event.target.closest(`[data-doc-lista="${this.prefix}"]`)) {
          return;
        }
        event.preventDefault();
        this.step(event.key === 'ArrowDown' ? 1 : -1);
      });
    }

    step(delta) {
      const buttons = this.buttons();
      if (!buttons.length) {
        return;
      }
      const current = buttons.indexOf(this.activeBtn);
      const next = Math.min(Math.max(current + delta, 0), buttons.length - 1);
      this.previewButton(buttons[next]);
      const row = buttons[next].closest('[data-doc-row]');
      if (row) {
        row.focus({ preventScroll: false });
      }
    }

    selectFirstAvailable() {
      const first = this.buttons()[0];
      if (first) {
        this.previewButton(first);
      }
    }

    previewButton(btn) {
      this.preview(btn.dataset.docUrl || btn.dataset.docLocalUrl || '', btn.dataset.docName || '', btn);
    }

    preview(url, name, activeBtn) {
      if (!url) {
        return;
      }

      let extensionSource = name || '';
      if (!extensionSource && url) {
        try {
          extensionSource = new URL(url, window.location.origin).pathname;
        } catch (_error) {
          extensionSource = url;
        }
      }
      const ext = (extensionSource.split('.').pop() || '').toLowerCase();

      document.querySelectorAll(`.doc-preview-btn[data-doc-prefix="${this.prefix}"]`).forEach((btn) => {
        btn.classList.remove('btn-primary', 'text-white');
        btn.classList.add('btn-outline-secondary');
        const row = btn.closest('[data-doc-row]');
        if (row) {
          row.classList.remove('active-doc');
          row.removeAttribute('aria-current');
        }
      });
      this.activeBtn = activeBtn || null;
      if (activeBtn) {
        activeBtn.classList.remove('btn-outline-secondary');
        activeBtn.classList.add('btn-primary', 'text-white');
        const row = activeBtn.closest('[data-doc-row]');
        if (row) {
          row.classList.add('active-doc');
          row.setAttribute('aria-current', 'true');
        }
      }

      this.openLink.href = url;
      this.openLink.classList.remove('disabled');
      this.openLink.setAttribute('aria-disabled', 'false');

      if (EXTENSOES_VISUALIZAVEIS.includes(ext)) {
        this.iframe.src = url;
        this.iframe.classList.remove('d-none');
        this.placeholder.classList.add('d-none');
        return;
      }

      this.iframe.src = 'about:blank';
      this.iframe.classList.add('d-none');
      this.placeholder.classList.remove('d-none');
      this.placeholder.textContent = this.unsupportedMessage;
    }
  }

  window.DocumentoPreviewWidget = DocumentoPreviewWidget;
  window.DOC_VIEWABLE_EXTENSIONS = EXTENSOES_VISUALIZAVEIS;
}());
