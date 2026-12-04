from django.test import SimpleTestCase
from django.urls import resolve, reverse


class ProcessoVerbasUrlTests(SimpleTestCase):
    def test_rotas_do_hub_e_spokes_de_processo_verbas(self):
        casos = [
            (
                "verbas_indenizatorias:processo_verbas_detail",
                "/verbas/processo/1/editar-verbas/",
            ),
            (
                "verbas_indenizatorias:processo_verbas_edit_capa",
                "/verbas/processo/1/editar-verbas/capa/",
            ),
            (
                "verbas_indenizatorias:processo_verbas_edit_pendencias",
                "/verbas/processo/1/editar-verbas/pendencias/",
            ),
            (
                "verbas_indenizatorias:processo_verbas_edit_documentos",
                "/verbas/processo/1/editar-verbas/documentos/",
            ),
        ]

        for route_name, expected_path in casos:
            with self.subTest(route_name=route_name):
                url = reverse(route_name, kwargs={"pk": 1})
                self.assertEqual(url, expected_path)
                self.assertEqual(resolve(url).kwargs["pk"], 1)
