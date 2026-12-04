"""URLconf de teste: a raiz do projeto com as ferramentas de desenvolvedor montadas (como em DEBUG=True)."""

from django.urls import include, path

from DjangoProject.urls import urlpatterns as _raiz

urlpatterns = [p for p in _raiz if str(p.pattern) != "desenvolvedor/"] + [
    path("desenvolvedor/", include("apps.desenvolvedor.urls")),
]
