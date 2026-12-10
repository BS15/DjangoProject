"""Funções utilitárias de acesso e ownership compartilhadas entre apps."""

from functools import wraps

from django.core.exceptions import PermissionDenied


def superuser_required(view_func):
    """Restringe a view a superusuários (403 para os demais)."""

    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not (request.user.is_authenticated and request.user.is_superuser):
            raise PermissionDenied
        return view_func(request, *args, **kwargs)

    return _wrapped


def any_permission_required(*permissions):
    """Exige que o usuário possua ao menos uma das permissões informadas (403 caso contrário)."""

    def decorator(view_func):
        @wraps(view_func)
        def _wrapped(request, *args, **kwargs):
            if not request.user.is_authenticated:
                raise PermissionDenied
            if not any(request.user.has_perm(perm) for perm in permissions):
                raise PermissionDenied
            return view_func(request, *args, **kwargs)

        return _wrapped

    return decorator


def user_can_access_document(user, document):
    """
    Returns True if the user is allowed to access the given document object.
    Extend this logic according to business rules (ownership, department, etc).
    """
    # Superusers and auditors always have access
    if user.is_superuser or user.has_perm("pagamentos.pode_auditar_conselho"):
        return True
    # Owner-based access (using existing utility)
    from .access_utils import user_is_entity_owner
    if user_is_entity_owner(user, document):
        return True
    # Process-based access
    # TODO: Add department/group-based rules as needed
    return (
        hasattr(document, "processo")
        and hasattr(document.processo, "responsavel")
        and document.processo.responsavel == user
    )


def user_is_entity_owner(user, entidade):
    """Retorna True quando o usuário é o dono funcional da entidade.

    Só vínculos explícitos contam: o próprio usuário no campo ou o credor ligado a ele
    (``credor.usuario``).
    """
    if user is None or entidade is None:
        return False

    campos_relacao = (
        "proponente",
        "beneficiario",
        "credor",
        "suprido",
        "solicitante",
        "criador",
    )

    user_pk = getattr(user, "pk", None)
    if user_pk is None:
        return False
    for campo in campos_relacao:
        relacionado = getattr(entidade, campo, None)
        if not relacionado:
            continue

        if relacionado == user:
            return True

        # Vínculo explícito credor → usuário. Igualdade de e-mail não concede propriedade:
        # o e-mail do credor é campo livre, editável pelo backoffice e pela importação.
        if getattr(relacionado, "usuario_id", None) == user_pk:
            return True

    return False
