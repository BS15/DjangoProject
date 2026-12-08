"""URLs da caixa de entrada de demandas."""

from django.urls import path

from apps.demandas import views

app_name = "demandas"

urlpatterns = [
    path("", views.caixa_entrada_view, name="caixa_entrada"),
    path("nova/", views.nova_view, name="nova"),
    path("<int:pk>/", views.detalhe_view, name="detalhe"),
    path("<int:pk>/editar/action/", views.editar_action, name="editar_action"),
    path("<int:pk>/documentos/action/", views.organizar_documentos_action, name="organizar_documentos_action"),
    path("<int:pk>/assumir/action/", views.assumir_action, name="assumir_action"),
    path("<int:pk>/juntar/action/", views.juntar_action, name="juntar_action"),
    path("<int:pk>/devolver/action/", views.devolver_action, name="devolver_action"),
    path("<int:pk>/reenvio/action/", views.reenvio_action, name="reenvio_action"),
    path("<int:pk>/descartar/action/", views.descartar_action, name="descartar_action"),
]
