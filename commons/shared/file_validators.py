"""Validadores compartilhados de arquivo para os apps de domínio."""

from pathlib import PurePosixPath

import magic
from django.core.exceptions import ValidationError

# Tipo real (magic bytes) → extensões aceitas para ele. O nome gravado precisa bater com o conteúdo:
# a entrega do arquivo decide o Content-Type pela extensão (ver tipo_conteudo_por_nome).
EXTENSOES_POR_MIME = {
    "application/pdf": (".pdf",),
    "image/jpeg": (".jpg", ".jpeg"),
    "image/png": (".png",),
}
ALLOWED_MIME_TYPES = set(EXTENSOES_POR_MIME)
_MIME_POR_EXTENSAO = {ext: mime for mime, exts in EXTENSOES_POR_MIME.items() for ext in exts}


def _extensao(nome) -> str:
    return PurePosixPath(str(nome or "")).suffix.lower()


def tipo_conteudo_por_nome(nome) -> str | None:
    """Content-Type de um arquivo aceito pelo sistema, pela extensão; None para qualquer outra."""
    return _MIME_POR_EXTENSAO.get(_extensao(nome))


def validar_arquivo_seguro(file):
    """
    Valida o tipo real do arquivo enviado com base em magic bytes e a extensão do nome.

    Aceita apenas arquivos PDF, JPEG e PNG, com extensão correspondente ao conteúdo
    (``.pdf``, ``.jpg``/``.jpeg``, ``.png``). Lança ``ValidationError`` quando o MIME
    detectado não estiver na lista permitida, quando a extensão não corresponder a ele ou
    quando a validação não puder ser executada.
    """
    if not file:
        return

    try:
        mime_type = magic.from_buffer(file.read(2048), mime=True)
        file.seek(0)
    except (magic.MagicException, OSError, TypeError, ValueError):
        raise ValidationError(
            "Não foi possível verificar o tipo do arquivo. "
            "Certifique-se de que o arquivo não está corrompido."
        )

    if mime_type not in ALLOWED_MIME_TYPES:
        raise ValidationError(
            f"Formato de arquivo não permitido ou aparenta estar corrompido/adulterado "
            f"(tipo detectado: {mime_type}). "
            f"Apenas PDF, JPEG e PNG são aceitos."
        )

    extensao = _extensao(getattr(file, "name", ""))
    if extensao not in EXTENSOES_POR_MIME[mime_type]:
        esperadas = ", ".join(EXTENSOES_POR_MIME[mime_type])
        raise ValidationError(
            f"A extensão do arquivo ({extensao or 'nenhuma'}) não corresponde ao conteúdo "
            f"({mime_type}): use {esperadas}."
        )


__all__ = ["ALLOWED_MIME_TYPES", "EXTENSOES_POR_MIME", "tipo_conteudo_por_nome", "validar_arquivo_seguro"]
