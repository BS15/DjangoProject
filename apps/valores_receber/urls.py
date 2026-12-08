"""URLs dos valores a receber."""

from django.urls import path

from apps.valores_receber import views

app_name = "valores_receber"

urlpatterns = [
    path("", views.lista_view, name="lista"),
    path("novo/", views.novo_view, name="novo"),
    path("<int:pk>/", views.detalhe_view, name="detalhe"),
    path("<int:pk>/editar/action/", views.editar_action, name="editar_action"),
    path("<int:pk>/notificar/action/", views.notificar_action, name="notificar_action"),
    path("<int:pk>/dispensar-contraditorio/action/", views.dispensar_contraditorio_action,
         name="dispensar_contraditorio_action"),
    path("<int:pk>/contingencia/action/", views.contingencia_action, name="contingencia_action"),
    path("<int:pk>/defesa/action/", views.defesa_action, name="defesa_action"),
    path("<int:pk>/decidir/action/", views.decidir_action, name="decidir_action"),
    path("<int:pk>/cancelar/action/", views.cancelar_action, name="cancelar_action"),
    path("<int:pk>/autorizacao-desconto/action/", views.autorizacao_action, name="autorizacao_action"),
    path("<int:pk>/recebimento/action/", views.recebimento_action, name="recebimento_action"),
]
