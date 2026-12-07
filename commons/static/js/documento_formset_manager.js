/* ──────────────────────────────────────────────────────────────────────────
   DOCUMENTO FORMSET JAVASCRIPT MANAGER (CANON)
   
   Reusable manager for document formset add/remove/reorder across all modules.
   Works with the _documento_formset_generic.html template.

   Reordenação: SortableJS (commons/static/vendor/sortablejs), pela alça, com
   toque e animação; Alt+↑/↓ move a linha focada. Arquivos soltos sobre a lista
   entram na posição de soltura.

   Gravação: nada é persistido antes do submit. Toda alteração (ordem, inclusão,
   remoção, tipo) acende o aviso de "alterações não salvas"; o submit principal
   abre um modal que resume as alterações e só envia após confirmação. Botões com
   `formaction` próprio (ex.: extrair código de barras) não passam pelo modal.
   
   Usage:
     new DocumentoFormsetManager('documentos');  // Initialize for prefix 'documentos'
───────────────────────────────────────────────────────────────────────────── */

class DocumentoFormsetManager {
  constructor(prefix) {
    this.prefix = prefix;
    this.containerSelector = `#document-list-${prefix}`;
    this.emptyFormSelector = `#empty-doc-form-${prefix}`;
    this.managementForm = `#id_${prefix}-TOTAL_FORMS`;
    this.badgeSelector = `#doc-count-badge-${prefix}`;
    this.dropzoneSelector = `#doc-dropzone-${prefix}`;
    this.dropInputSelector = `#drop-upload-input-${prefix}`;
    this.selectDropFilesBtnSelector = `#select-drop-files-${prefix}`;
    this.addDocRowBtnSelector = `.add-doc-row-btn[data-doc-prefix="${prefix}"]`;
    this.batchTypeSelectSelector = `#batch-doc-type-${prefix}`;
    this.batchFeedbackSelector = `#batch-doc-feedback-${prefix}`;
    this.batchApplyTypeSelector = `.batch-apply-type-btn[data-doc-prefix="${prefix}"]`;
    this.batchSelectAllSelector = `.batch-select-all-docs-btn[data-doc-prefix="${prefix}"]`;
    this.batchClearSelectionSelector = `.batch-clear-docs-btn[data-doc-prefix="${prefix}"]`;
    this.typeFieldSelector = 'select[name$="-tipo"]';
    this.sortable = null;
    this.unsavedSelector = `#doc-unsaved-${prefix}`;
    this.initialState = null;
    this.dirty = false;
    this.allowLeave = false;
    this.confirmed = false;
    this.form = null;
    this.modal = null;

    this.init();
  }

  init() {
    if (!$(this.containerSelector).length) {
      return;
    }
    this.attachEventHandlers();
    this.bindDropzone();
    this.bindListDrop();
    this.bindBatchTypeControls();
    this.bindKeyboardReorder();
    this.makeFormsetDraggable();
    this.syncOrderFields();
    this.updateDocumentCount();
    this.initialState = this.captureState();
    this.bindUnsavedGuard();
  }

  attachEventHandlers() {
    $(this.containerSelector).on('click', '.remove-doc-btn', (e) => {
      e.preventDefault();
      const row = $(e.target).closest('.document-row');
      this.removeDocument(row);
    });

    $(this.containerSelector).on('change', 'input[type="file"][name$="-arquivo"]', (e) => {
      const row = $(e.target).closest('.document-row');
      const file = e.target.files && e.target.files[0] ? e.target.files[0] : null;
      this.ensureTipoSelection(row, file ? file.name : '');
      this.updateLocalPreviewButton(row, file);
    });

    $(this.containerSelector).on('change', 'select[name$="-tipo"]', () => this.refreshDirtyState());

    $(document).on('click', this.addDocRowBtnSelector, (e) => {
      e.preventDefault();
      this.addDocument();
    });
  }

  bindBatchTypeControls() {
    $(document).on('click', this.batchSelectAllSelector, (e) => {
      e.preventDefault();
      this.getVisibleRows().find('.doc-batch-check').prop('checked', true);
      this.setBatchFeedback('');
    });

    $(document).on('click', this.batchClearSelectionSelector, (e) => {
      e.preventDefault();
      this.getVisibleRows().find('.doc-batch-check').prop('checked', false);
      this.setBatchFeedback('');
    });

    $(document).on('click', this.batchApplyTypeSelector, (e) => {
      e.preventDefault();
      const selectedType = $(this.batchTypeSelectSelector).val();
      if (!selectedType) {
        this.setBatchFeedback('Selecione um tipo de documento para aplicar em lote.', true);
        return;
      }
      const selectedRows = this.getSelectedRows();
      if (!selectedRows.length) {
        this.setBatchFeedback('Selecione ao menos um documento para aplicar o tipo em lote.', true);
        return;
      }
      selectedRows.each((_index, rowEl) => {
        const typeField = $(rowEl).find(this.typeFieldSelector).first();
        if (typeField.length) {
          typeField.val(selectedType).trigger('change');
        }
      });
      this.setBatchFeedback(`Tipo aplicado em ${selectedRows.length} documento(s).`);
    });
  }

  setBatchFeedback(message, isError = false) {
    const feedback = $(this.batchFeedbackSelector);
    if (!feedback.length) {
      return;
    }
    feedback.text(message || '');
    feedback.toggleClass('text-danger', Boolean(isError));
    feedback.toggleClass('text-muted', !isError);
  }

  bindDropzone() {
    const dropzone = $(this.dropzoneSelector);
    const input = $(this.dropInputSelector);
    const selectBtn = $(this.selectDropFilesBtnSelector);

    if (!dropzone.length || !input.length || !selectBtn.length) {
      return;
    }

    selectBtn.on('click', (e) => {
      e.preventDefault();
      input.trigger('click');
    });

    input.on('change', (e) => {
      this.addFiles(e.target.files);
      e.target.value = '';
    });

    dropzone.on('dragenter dragover', (e) => {
      e.preventDefault();
      e.stopPropagation();
      dropzone.addClass('border-primary');
    });

    dropzone.on('dragleave', (e) => {
      e.preventDefault();
      e.stopPropagation();
      dropzone.removeClass('border-primary');
    });

    dropzone.on('drop', (e) => {
      e.preventDefault();
      e.stopPropagation();
      dropzone.removeClass('border-primary');
      const originalEvent = e.originalEvent || {};
      const dataTransfer = originalEvent.dataTransfer || null;
      const files = dataTransfer ? dataTransfer.files : null;
      this.addFiles(files);
    });
  }

  addFiles(fileList, beforeRow = null) {
    if (!fileList || !fileList.length) {
      return;
    }
    Array.from(fileList).forEach((file) => this.addDocument({ file, beforeRow }));
  }

  addDocument({ file = null, beforeRow = null } = {}) {
    const container = $(this.containerSelector);
    const emptyForm = $(this.emptyFormSelector);
    const totalForms = parseInt($(this.managementForm).val(), 10);
    const startSearchIndex = Math.max(totalForms - 1, 0);
    const nextFormIndex = this.getNextFormIndex(startSearchIndex);

    if (!emptyForm.length || isNaN(totalForms) || nextFormIndex < 0) {
      return;
    }

    const newForm = emptyForm.clone();
    newForm.removeAttr('id');

    newForm.find('*').each(function () {
      const el = $(this);
      ['name', 'id', 'for'].forEach((attr) => {
        const value = el.attr(attr);
        if (value && value.includes('__prefix__')) {
          el.attr(attr, value.replace(/__prefix__/g, nextFormIndex));
        }
      });
    });

    newForm.attr('data-form-index', nextFormIndex);
    newForm.show();
    if (beforeRow && beforeRow.length && beforeRow.parent().is(container)) {
      newForm.insertBefore(beforeRow);
    } else {
      container.append(newForm);
    }

    $(this.managementForm).val(Math.max(totalForms, nextFormIndex + 1));
    this.ensureTipoSelection(newForm, file ? file.name : '');

    if (file) {
      const fileInput = newForm.find(`input[type="file"][name="${this.prefix}-${nextFormIndex}-arquivo"]`);
      if (fileInput.length && typeof DataTransfer !== 'undefined') {
        try {
          const dt = new DataTransfer();
          dt.items.add(file);
          fileInput[0].files = dt.files;
          // Reusa o handler de `change` para centralizar `ensureTipoSelection` e
          // `updateLocalPreviewButton` no mesmo fluxo, evitando lógica duplicada.
          fileInput.trigger('change');
        } catch (error) {
          console.warn('Não foi possível vincular automaticamente o arquivo ao formulário.', error);
          this.setBatchFeedback(
            `Não foi possível anexar automaticamente "${file.name || 'arquivo'}". Selecione-o manualmente na linha criada.`,
            true,
          );
          this.updateLocalPreviewButton(newForm, file);
        }
      } else {
        this.setBatchFeedback(
          `Seu navegador não permitiu anexar automaticamente "${file.name || 'arquivo'}". Selecione-o manualmente na linha criada.`,
          true,
        );
        this.updateLocalPreviewButton(newForm, file);
      }
    }
    this.syncOrderFields();
    this.updateDocumentCount();
    this.refreshDirtyState();
  }

  getNextFormIndex(preferredIndex = 0) {
    const usedIndexes = new Set();
    const pattern = new RegExp(`^${this.prefix}-(\\d+)-`);
    $(this.containerSelector).find('[name]').each((_index, field) => {
      const fieldName = field.name || '';
      const match = fieldName.match(pattern);
      if (match) {
        usedIndexes.add(parseInt(match[1], 10));
      }
    });

    if (!usedIndexes.has(preferredIndex)) {
      return preferredIndex;
    }

    let candidate = preferredIndex + 1;
    while (usedIndexes.has(candidate)) {
      candidate += 1;
    }
    return candidate;
  }

  removeDocument(row) {
    this.clearLocalPreviewButton(row);
    const deleteCheckbox = row.find('.django-delete-checkbox input[type="checkbox"]');
    
    if (deleteCheckbox.length) {
      // Mark for deletion (formset convention)
      deleteCheckbox.prop('checked', true);
      row.hide();
    } else {
      row.remove();
    }

    this.syncOrderFields();
    this.updateDocumentCount();
    this.refreshDirtyState();
  }

  makeFormsetDraggable() {
    if (this.sortable) {
      return;
    }
    if (typeof Sortable === 'undefined') {
      console.warn('SortableJS não carregado (vendor/sortablejs/Sortable.min.js). Use Alt+↑/↓ para reordenar.');
      return;
    }
    const container = $(this.containerSelector)[0];
    if (!container || !container.querySelector('.drag-handle-btn') && !$(this.emptyFormSelector).find('.drag-handle-btn').length) {
      return;
    }
    this.sortable = Sortable.create(container, {
      handle: '.drag-handle-btn',
      draggable: '.document-row',
      animation: 150,
      ghostClass: 'doc-sortable-ghost',
      chosenClass: 'doc-sortable-chosen',
      onEnd: () => {
        this.syncOrderFields();
        this.refreshDirtyState();
      },
    });
  }

  bindKeyboardReorder() {
    $(this.containerSelector).on('keydown', '.document-row', (e) => {
      if (!e.altKey || (e.key !== 'ArrowUp' && e.key !== 'ArrowDown')) {
        return;
      }
      e.preventDefault();
      const row = $(e.currentTarget);
      const rows = this.getVisibleRows();
      const index = rows.index(row);
      const target = e.key === 'ArrowUp' ? rows.eq(index - 1) : rows.eq(index + 1);
      if (index < 0 || !target.length || (e.key === 'ArrowUp' && index === 0)) {
        return;
      }
      if (e.key === 'ArrowUp') {
        row.insertBefore(target);
      } else {
        row.insertAfter(target);
      }
      row.find('.drag-handle-btn').first().trigger('focus');
      this.syncOrderFields();
      this.refreshDirtyState();
    });
  }

  bindListDrop() {
    const container = $(this.containerSelector);
    const hasFiles = (e) => {
      const dt = e.originalEvent && e.originalEvent.dataTransfer;
      return !!(dt && Array.from(dt.types || []).includes('Files'));
    };
    const clearMarks = () => {
      container.removeClass('doc-list-drop-target');
      container.find('.doc-drop-before').removeClass('doc-drop-before');
    };
    const rowBelowPointer = (clientY) => this.getVisibleRows().filter((_, rowEl) => {
      const rect = rowEl.getBoundingClientRect();
      return clientY < rect.top + rect.height / 2;
    }).first();

    container.on('dragover', (e) => {
      if (!hasFiles(e) || !$(this.dropzoneSelector).length) {
        return;
      }
      e.preventDefault();
      clearMarks();
      container.addClass('doc-list-drop-target');
      rowBelowPointer(e.originalEvent.clientY).addClass('doc-drop-before');
    });
    container.on('dragleave', (e) => {
      if (!container[0].contains(e.originalEvent.relatedTarget)) {
        clearMarks();
      }
    });
    container.on('drop', (e) => {
      if (!hasFiles(e) || !$(this.dropzoneSelector).length) {
        return;
      }
      e.preventDefault();
      const beforeRow = rowBelowPointer(e.originalEvent.clientY);
      clearMarks();
      this.addFiles(e.originalEvent.dataTransfer.files, beforeRow.length ? beforeRow : null);
    });
  }

  /* ── Estado, alterações não salvas e confirmação ─────────────────────── */

  rowId(rowEl) {
    const id = (rowEl.getAttribute('data-doc-id') || '').trim();
    return /^\d+$/.test(id) ? id : null;
  }

  rowTipo(row) {
    const select = row.find('select[name$="-tipo"]').first();
    return {
      value: select.val() || '',
      label: select.length ? (select.find('option:selected').text() || '').trim() : '',
    };
  }

  rowFileName(row) {
    const input = row.find('input[type="file"][name$="-arquivo"]')[0];
    if (input && input.files && input.files[0]) {
      return input.files[0].name;
    }
    const existing = row.find('[title]').filter((_, el) => el.classList.contains('text-success')).first();
    return existing.length ? existing.attr('title').split('/').pop() : '';
  }

  captureState() {
    const rows = [];
    this.getVisibleRows().each((_, rowEl) => {
      const row = $(rowEl);
      rows.push({ id: this.rowId(rowEl), tipo: this.rowTipo(row).value, hasFile: !!this.rowFileName(row) });
    });
    return rows;
  }

  computeChanges() {
    const initial = this.initialState || [];
    const initialIds = initial.filter((r) => r.id).map((r) => r.id);
    const initialTipo = Object.fromEntries(initial.filter((r) => r.id).map((r) => [r.id, r.tipo]));

    const finalRows = [];
    this.getVisibleRows().each((index, rowEl) => {
      const row = $(rowEl);
      const id = this.rowId(rowEl);
      const tipo = this.rowTipo(row);
      finalRows.push({
        row,
        id,
        position: index + 1,
        tipoLabel: tipo.label || 'Sem tipo',
        fileName: this.rowFileName(row),
        isNew: !id,
        retyped: !!id && initialTipo[id] !== undefined && initialTipo[id] !== tipo.value,
      });
    });

    const remainingIds = finalRows.filter((r) => r.id).map((r) => r.id);
    const initialRemaining = initialIds.filter((id) => remainingIds.includes(id));
    finalRows.forEach((r) => {
      r.moved = !!r.id && initialRemaining.indexOf(r.id) !== remainingIds.indexOf(r.id);
    });

    const removed = initialIds.filter((id) => !remainingIds.includes(id)).length;
    const added = finalRows.filter((r) => r.isNew && r.fileName).length;
    const blankNew = finalRows.filter((r) => r.isNew && !r.fileName).length;
    const moved = finalRows.filter((r) => r.moved).length;
    const retyped = finalRows.filter((r) => r.retyped).length;
    return {
      finalRows, removed, added, blankNew, moved, retyped,
      any: removed + added + blankNew + moved + retyped > 0,
    };
  }

  refreshDirtyState() {
    if (!this.initialState) {
      return;
    }
    const changes = this.computeChanges();
    this.dirty = changes.any;
    changes.finalRows.forEach((r) => r.row.toggleClass('doc-moved', r.moved));
    const banner = $(this.unsavedSelector);
    banner.toggleClass('d-none', !this.dirty);
  }

  bindUnsavedGuard() {
    const container = $(this.containerSelector);
    this.form = container.closest('form')[0] || null;

    $(document).on('click', `.doc-discard-btn[data-doc-prefix="${this.prefix}"]`, (e) => {
      e.preventDefault();
      this.allowLeave = true;
      window.location.reload();
    });

    window.addEventListener('beforeunload', (e) => {
      if (this.dirty && !this.allowLeave) {
        e.preventDefault();
        e.returnValue = '';
      }
    });

    if (!this.form) {
      return;
    }
    // Fase de captura: roda antes dos demais handlers de submit do formulário.
    this.form.addEventListener('submit', (e) => {
      const submitter = e.submitter || null;
      const ownAction = submitter && submitter.hasAttribute('formaction');
      if (ownAction || this.confirmed || !this.dirty) {
        this.allowLeave = true;
        return;
      }
      e.preventDefault();
      e.stopImmediatePropagation();
      this.openConfirmModal(submitter);
    }, true);
  }

  describeChanges(changes) {
    const parts = [];
    const plural = (n, um, varios) => `${n} ${n === 1 ? um : varios}`;
    if (changes.moved) parts.push(plural(changes.moved, 'documento reordenado', 'documentos reordenados'));
    if (changes.added) parts.push(plural(changes.added, 'documento adicionado', 'documentos adicionados'));
    if (changes.removed) parts.push(plural(changes.removed, 'documento removido', 'documentos removidos'));
    if (changes.retyped) parts.push(plural(changes.retyped, 'com tipo alterado', 'com tipo alterado'));
    if (changes.blankNew) parts.push(plural(changes.blankNew, 'linha nova sem arquivo (será ignorada)', 'linhas novas sem arquivo (serão ignoradas)'));
    return parts;
  }

  ensureModal() {
    if (this.modal) {
      return this.modal;
    }
    const id = `doc-confirm-modal-${this.prefix}`;
    const wrapper = document.createElement('div');
    wrapper.innerHTML = `
      <div class="modal fade" id="${id}" tabindex="-1" aria-labelledby="${id}-title" aria-hidden="true">
        <div class="modal-dialog modal-lg modal-dialog-scrollable">
          <div class="modal-content">
            <div class="modal-header">
              <h5 class="modal-title" id="${id}-title"><i class="bi bi-clipboard-check me-1"></i> Confirmar alterações nos documentos</h5>
              <button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="Fechar"></button>
            </div>
            <div class="modal-body">
              <ul class="mb-3" data-role="resumo"></ul>
              <h6 class="small text-secondary fw-bold">Ordem final</h6>
              <ol class="list-group list-group-numbered small" data-role="ordem"></ol>
            </div>
            <div class="modal-footer">
              <button type="button" class="btn btn-secondary" data-bs-dismiss="modal">Voltar e revisar</button>
              <button type="button" class="btn btn-success fw-bold" data-role="confirmar"><i class="bi bi-check-lg"></i> Confirmar e salvar</button>
            </div>
          </div>
        </div>
      </div>`;
    document.body.appendChild(wrapper.firstElementChild);
    const el = document.getElementById(id);
    this.modal = { el, instance: window.bootstrap ? new window.bootstrap.Modal(el) : null };
    return this.modal;
  }

  openConfirmModal(submitter) {
    const changes = this.computeChanges();
    const summary = this.describeChanges(changes);
    const modal = this.ensureModal();

    if (!modal.instance) {
      // Sem Bootstrap JS: confirmação nativa como último recurso.
      if (window.confirm(`Confirmar alterações?\n\n${summary.join('\n')}`)) {
        this.submitConfirmed(submitter);
      }
      return;
    }

    const resumo = modal.el.querySelector('[data-role="resumo"]');
    resumo.replaceChildren(...summary.map((texto) => {
      const li = document.createElement('li');
      li.textContent = texto;
      return li;
    }));

    const ordem = modal.el.querySelector('[data-role="ordem"]');
    ordem.replaceChildren(...changes.finalRows.map((r) => {
      const li = document.createElement('li');
      li.className = 'list-group-item d-flex justify-content-between align-items-start gap-2';
      const texto = document.createElement('div');
      texto.className = 'ms-2 me-auto text-truncate';
      const tipo = document.createElement('strong');
      tipo.textContent = r.tipoLabel;
      const nome = document.createElement('div');
      nome.className = 'text-muted text-truncate';
      nome.textContent = r.fileName || '(sem arquivo)';
      texto.append(tipo, nome);
      li.appendChild(texto);
      const tags = [];
      if (r.isNew) tags.push(['novo', 'bg-success']);
      if (r.moved) tags.push(['movido', 'bg-warning text-dark']);
      if (r.retyped) tags.push(['tipo alterado', 'bg-info text-dark']);
      tags.forEach(([rotulo, classe]) => {
        const badge = document.createElement('span');
        badge.className = `badge ${classe}`;
        badge.textContent = rotulo;
        li.appendChild(badge);
      });
      return li;
    }));

    const confirmar = modal.el.querySelector('[data-role="confirmar"]');
    confirmar.onclick = () => {
      modal.instance.hide();
      this.submitConfirmed(submitter);
    };
    modal.instance.show();
  }

  submitConfirmed(submitter) {
    this.confirmed = true;
    this.allowLeave = true;
    if (typeof this.form.requestSubmit === 'function') {
      this.form.requestSubmit(submitter && submitter.form === this.form ? submitter : undefined);
    } else {
      this.form.submit();
    }
  }

  getVisibleRows() {
    return $(this.containerSelector).find('.document-row:visible');
  }

  getSelectedRows() {
    return this.getVisibleRows().filter((_, rowEl) => {
      const row = $(rowEl);
      return row.find('.doc-batch-check').is(':checked');
    });
  }

  syncOrderFields() {
    this.getVisibleRows().each((index, rowEl) => {
      const row = $(rowEl);
      const orderInput = row.find('input[name$="-ordem"]').first();
      if (orderInput.length) {
        orderInput.val(index + 1);
      }
      row.find('.doc-position-badge').first().text(index + 1);
    });
  }

  updateDocumentCount() {
    const count = this.getVisibleRows().length;
    $(this.badgeSelector).text(`${count} doc(s)`);
  }

  ensureTipoSelection(row, fileName = '') {
    const selectTipo = row.find('select[name$="-tipo"]').first();
    if (!selectTipo.length || selectTipo.val()) {
      return;
    }

    const normalizedFileName = this.normalizeText(fileName || '');
    const preferredOption = selectTipo.find('option').filter((_, option) => {
      const value = (option.value || '').trim();
      if (!value) {
        return false;
      }
      const label = this.normalizeText(option.text || '');
      const hasOrcamentoHint = DOC_ORCAMENTO_FILENAME_HINTS
        .some((hint) => normalizedFileName.includes(hint));
      if (hasOrcamentoHint) {
        return label.includes(DOC_ORCAMENTO_LABEL_HINT);
      }
      return label.includes(DOC_DEFAULT_LABEL_HINT);
    }).first();

    if (preferredOption.length) {
      selectTipo.val(preferredOption.val());
      return;
    }

    const firstValidOption = selectTipo.find('option').filter((_, option) => (option.value || '').trim()).first();
    if (firstValidOption.length) {
      selectTipo.val(firstValidOption.val());
    }
  }

  updateLocalPreviewButton(row, file) {
    if (window.Miniaturas) {
      window.Miniaturas.deArquivo(row.find('[data-miniatura]')[0], file || null);
    }
    const previewBtn = row.find(`.doc-preview-btn[data-doc-prefix="${this.prefix}"]`).first();
    if (!previewBtn.length) {
      return;
    }

    this.revokePreviewBlobUrl(previewBtn);

    if (!file) {
      previewBtn.attr('data-doc-local-url', '');
      previewBtn.attr('data-doc-name', '');
      previewBtn.addClass('d-none');
      return;
    }

    const localUrl = URL.createObjectURL(file);
    previewBtn.attr('data-doc-local-url', localUrl);
    previewBtn.attr('data-doc-name', file.name || '');
    previewBtn.removeClass('d-none');
  }

  clearLocalPreviewButton(row) {
    const miniatura = row.find('[data-miniatura]')[0];
    if (window.Miniaturas && miniatura && (miniatura.getAttribute('data-miniatura-url') || '').startsWith('blob:')) {
      window.Miniaturas.limpar(miniatura);
    }
    const previewBtn = row.find(`.doc-preview-btn[data-doc-prefix="${this.prefix}"]`).first();
    if (!previewBtn.length) {
      return;
    }
    this.revokePreviewBlobUrl(previewBtn);
  }

  revokePreviewBlobUrl(previewBtn) {
    const localUrl = previewBtn.attr('data-doc-local-url');
    if (localUrl && localUrl.startsWith('blob:')) {
      URL.revokeObjectURL(localUrl);
      previewBtn.attr('data-doc-local-url', '');
    }
  }

  normalizeText(value) {
    return (value || '')
      .toString()
      .toLowerCase()
      .normalize('NFD')
      .replace(/[\u0300-\u036f]/g, '');
  }
}

const DOC_ORCAMENTO_FILENAME_HINTS = ['empenho', 'orcament'];
const DOC_ORCAMENTO_LABEL_HINT = 'orcament';
const DOC_DEFAULT_LABEL_HINT = 'outro';

// Auto-initialize for common prefixes (optional convenience)
document.addEventListener('DOMContentLoaded', function() {
  // Check for presence of standard document formset containers
  ['documentos', 'docorc', 'docfiscal'].forEach(prefix => {
    if ($(`#document-list-${prefix}`).length) {
      window[`docManager_${prefix}`] = new DocumentoFormsetManager(prefix);
    }
  });
});
