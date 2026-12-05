"""Download seguro de documentos do processo por perfil canônico.

Quem opera uma etapa da esteira precisa abrir os anexos do processo: o backoffice gere
"capa, documentos e pendências" (catalogo_permissoes_grupos.md) e revisa anexos na
conferência (guia 3.9); o ordenador decide a autorização (pagamentos.md §11) e a
contadora revisa o processo na contabilização (§15). O conselho tem acesso de auditoria.
Usuário sem vínculo nem perfil continua sem acesso.
"""

import pytest
from django.urls import reverse

from apps.pagamentos.domain_models import ProcessoStatus

pytestmark = pytest.mark.django_db

ACESSO_ESPERADO = {
    "operador": 200, "supervisor": 200, "ordenador": 200, "contador": 200,
    "conselheiro": 200, "admin": 200, "sem_permissao": 403,
}
NEGADOS_HOJE = {"operador", "supervisor", "ordenador", "contador"}


@pytest.mark.parametrize(
    "perfil",
    [pytest.param(p, marks=[pytest.mark.known_bug("BUG-057")] if p in NEGADOS_HOJE else [], id=p)
     for p in ACESSO_ESPERADO],
)
def test_documento_do_processo_abre_para_quem_opera_a_esteira(builder, personas, perfil):
    processo = builder.em_status(ProcessoStatus.A_PAGAR_ENVIADO_PARA_AUTORIZACAO)
    documento = processo.documentos.first()
    url = reverse("pagamentos:arquivo_seguro_detail", args=["processo", documento.pk])

    assert personas[perfil].get(url).status_code == ACESSO_ESPERADO[perfil]
