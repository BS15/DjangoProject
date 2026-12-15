"""Views de contingencia: paineis (GET) e acoes (POST)."""

from .actions import *
from .panels import *

__all__ = [
    "add_contingencia_diaria_action",
    "add_contingencia_diaria_view",
]
