from django.urls import path

from commons.integracoes import views

app_name = "integracoes"

urlpatterns = [
    path("", views.integracoes_view, name="painel"),
    path("conciliacao/", views.conciliacao_view, name="conciliacao"),
    path("envios/<int:pk>/reenviar/action/", views.reenviar_envio_action, name="reenviar_envio_action"),
    path("envios/<int:pk>/desistir/action/", views.desistir_envio_action, name="desistir_envio_action"),
    path("sincronizar/action/", views.sincronizar_action, name="sincronizar_action"),
    path("simular-demanda/action/", views.simular_demanda_action, name="simular_demanda_action"),
    path("sistema-processos/aviso/", views.aviso_view, name="aviso_sistema_processos_action"),
]
