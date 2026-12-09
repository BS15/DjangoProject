"""``commons/static/js/ui/selecao_lote.js``: marcar todos, contador, botão e confirmação."""

from tests.e2e.conftest import abrir_pagina, esperar_ate

HTML = """<!DOCTYPE html><html><body>
<form id="f" method="post" action="/agrupar/">
  <input type="checkbox" data-lote-mestre="g">
  <input type="checkbox" name="ids" value="1" data-lote-item="g">
  <input type="checkbox" name="ids" value="2" data-lote-item="g">
</form>
<button type="submit" form="f" data-lote-acao="g" data-lote-confirmar="Confirma?">
  Agrupar <span data-lote-contador="g">0</span></button>
<script src="/static/js/ui/selecao_lote.js"></script>
</body></html>"""


def test_selecao_em_lote():
    with abrir_pagina(HTML, {}, estaticos=True) as estado:
        page = estado.page
        envios = []
        page.on("request", lambda r: envios.append(r.post_data) if r.method == "POST" else None)
        page.wait_for_function("document.querySelector('[data-lote-acao]').disabled === true")

        page.check("[data-lote-item][value='1']")
        assert page.inner_text("[data-lote-contador]") == "1"
        assert page.evaluate("document.querySelector('[data-lote-mestre]').indeterminate")
        assert page.is_enabled("[data-lote-acao]")

        page.check("[data-lote-mestre]")
        assert page.inner_text("[data-lote-contador]") == "2"

        page.click("[data-lote-acao]")
        esperar_ate(page, lambda: envios)
        assert estado.alertas == []  # confirm() é aceito pelo fixture, não é alert
        assert envios and "ids=1" in envios[0] and "ids=2" in envios[0]
        assert estado.erros_js == []
