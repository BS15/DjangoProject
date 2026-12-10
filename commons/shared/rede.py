"""Endereço IP do cliente atrás de proxy reverso confiável."""

import ipaddress

from django.conf import settings


def _redes_confiaveis():
    redes = []
    for item in getattr(settings, "PROXIES_CONFIAVEIS", ()) or ():
        try:
            redes.append(ipaddress.ip_network(item.strip(), strict=False))
        except ValueError:
            continue
    return redes


def _ip_valido(valor):
    try:
        return ipaddress.ip_address((valor or "").strip())
    except ValueError:
        return None


def ip_do_cliente(request):
    """Retorna o IP do cliente.

    ``X-Forwarded-For`` só é lido quando a conexão vem de um proxy listado em
    ``PROXIES_CONFIAVEIS``; nesse caso vale a entrada mais à direita que não seja de proxy
    confiável (as da esquerda são enviadas pelo próprio cliente e podem ser forjadas).
    """
    remoto = request.META.get("REMOTE_ADDR")
    ip_remoto = _ip_valido(remoto)
    redes = _redes_confiaveis()
    if ip_remoto is None or not any(ip_remoto in rede for rede in redes):
        return remoto
    cadeia = [p for p in request.META.get("HTTP_X_FORWARDED_FOR", "").split(",") if p.strip()]
    for parte in reversed(cadeia):
        ip = _ip_valido(parte)
        if ip is None:
            break
        if not any(ip in rede for rede in redes):
            return str(ip)
    return remoto
