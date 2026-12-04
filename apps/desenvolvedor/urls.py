"""URLs do aplicativo do desenvolvedor (montadas apenas com DEBUG=True)."""

from django.urls import path

from apps.desenvolvedor import health_check_views as health_views
from apps.desenvolvedor import views_desenvolvedor as dev_views

app_name = 'desenvolvedor'

urlpatterns = [
    path('dados-fake/', dev_views.gerar_dados_fake_view, name='gerar_dados_fake_list'),
    path('permissoes/', dev_views.painel_permissoes_dev_view, name='permissoes_dev_list'),
    path('api/permissoes/', dev_views.api_permissoes_dev_view, name='api_permissoes_dev'),
    path('pdfs/', dev_views.painel_teste_pdfs, name='teste_pdfs_list'),
    path('pdfs/<str:doc_type>/', dev_views.gerar_pdf_fake_view, name='pdf_fake_detail'),
    path(
        'processo/<int:pk>/pdf-dummy/',
        dev_views.gerar_dummy_pdf_view,
        name='gerar_dummy_pdf_action',
    ),
    path('api/saude/', health_views.connection_status_dashboard, name='api_saude_conexoes'),
    path('api/saude/autentique/', health_views.health_check_autentique, name='api_saude_autentique'),
]
