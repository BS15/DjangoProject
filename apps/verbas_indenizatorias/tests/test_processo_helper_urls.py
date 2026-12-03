from types import SimpleNamespace

from django.test import SimpleTestCase

from apps.verbas_indenizatorias.views.processo.helpers import (
    _montar_cards_documentos_verba,
)


class ProcessoVerbasHelperUrlTests(SimpleTestCase):
    def test_document_cards_use_registered_namespaced_routes(self):
        diaria = SimpleNamespace(
            id=1,
            beneficiario=SimpleNamespace(nome="Beneficiario"),
            prestacao_contas=None,
        )
        reembolso = SimpleNamespace(
            id=2,
            beneficiario=SimpleNamespace(nome="Beneficiario"),
            documentos=SimpleNamespace(all=lambda: []),
        )
        jeton = SimpleNamespace(
            id=3,
            beneficiario=SimpleNamespace(nome="Beneficiario"),
            documentos=SimpleNamespace(all=lambda: []),
        )
        auxilio = SimpleNamespace(
            id=4,
            beneficiario=SimpleNamespace(nome="Beneficiario"),
            documentos=SimpleNamespace(all=lambda: []),
        )

        cards, _ = _montar_cards_documentos_verba(
            diarias=[diaria],
            reembolsos=[reembolso],
            jetons=[jeton],
            auxilios=[auxilio],
        )

        self.assertEqual(
            [card["gerenciar_url"] for card in cards],
            [
                "/verbas/diarias/1/gerenciar/",
                "/verbas/reembolsos/2/gerenciar/",
                "/verbas/jetons/3/gerenciar/",
                "/verbas/auxilios/4/gerenciar/",
            ],
        )
