"""Relógio da simulação: durante cada dia simulado, o sistema enxerga aquele dia como "hoje".

Sem isto, a tramitação ficava registrada na data real em que a simulação rodou (ex.: tudo em 08/12/2026
entre 12:14 e 12:17), e as guardas que comparam com "hoje" (vencimento, prazos) usavam a data errada.
O GeCap só lê o relógio por ``django.utils.timezone`` (``now``/``localdate``), então basta trocar ``now``.
A hora do dia continua a real, para manter a ordem dos registros dentro do mesmo dia.
"""

from __future__ import annotations

import contextlib
import datetime as dt
from unittest import mock

from django.utils import timezone

_agora_real = timezone.now


def agora_no_dia(dia: dt.date) -> dt.datetime:
    real = timezone.localtime(_agora_real())
    return timezone.make_aware(dt.datetime.combine(dia, real.time().replace(tzinfo=None)))


@contextlib.contextmanager
def no_dia(dia: dt.date):
    with mock.patch.object(timezone, "now", lambda: agora_no_dia(dia)):
        yield
