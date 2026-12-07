/* ──────────────────────────────────────────────────────────────────────────
   ORDENAÇÃO POR CABEÇALHO (base_list.html e base_batch.html)

   Todo <th data-campo="x"> sem a classe .no-sort vira clicável e alterna
   ?ordem=x&direcao=asc|desc na URL (lido no servidor por resolver_parametros_ordenacao).
───────────────────────────────────────────────────────────────────────────── */
(function () {
    var sortableHeaders = Array.from(document.querySelectorAll('th[data-campo]:not(.no-sort)'));
    if (!sortableHeaders.length) {
        return;
    }

    var params = new URLSearchParams(window.location.search);
    var ordemAtual = params.get('ordem') || '';
    var direcaoAtual = params.get('direcao') || 'asc';

    sortableHeaders.forEach(function (th) {
        var campo = th.getAttribute('data-campo');
        if (!campo) {
            return;
        }

        th.style.cursor = 'pointer';
        th.setAttribute('title', 'Clique para ordenar');

        var indicator = th.querySelector('.sort-indicator');
        if (!indicator) {
            indicator = document.createElement('span');
            indicator.className = 'sort-indicator ms-1 text-light-emphasis';
            th.appendChild(indicator);
        }
        if (ordemAtual === campo) {
            indicator.innerHTML = direcaoAtual === 'asc'
                ? '<i class="bi bi-sort-down"></i>'
                : '<i class="bi bi-sort-up"></i>';
        } else {
            indicator.innerHTML = '<i class="bi bi-arrow-down-up"></i>';
        }

        th.addEventListener('click', function () {
            var proxDirecao = 'asc';
            if (ordemAtual === campo) {
                proxDirecao = direcaoAtual === 'asc' ? 'desc' : 'asc';
            } else {
                proxDirecao = 'asc';
            }

            var nextParams = new URLSearchParams(window.location.search);
            nextParams.set('ordem', campo);
            nextParams.set('direcao', proxDirecao);
            window.location.search = nextParams.toString();
        });
    });
}());
