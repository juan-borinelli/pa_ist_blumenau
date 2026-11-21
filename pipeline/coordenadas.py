"""Problema 3 · Coordenadas geográficas lançadas como resultado do ensaio 8438."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from decimal import Decimal

_RE_COORD = re.compile(r"^\s*(-?\d{1,2}\.\d+)\s*,\s*(-?\d{1,3}\.\d+)\s*$")
# Caixa aproximada de Santa Catarina (sanidade, não validação legal)
_SC_LAT = (Decimal("-29.4"), Decimal("-25.9"))
_SC_LON = (Decimal("-53.9"), Decimal("-48.3"))


@dataclass(frozen=True)
class Coordenada:
    latitude: Decimal
    longitude: Decimal

    @property
    def em_santa_catarina(self) -> bool:
        return _SC_LAT[0] <= self.latitude <= _SC_LAT[1] and _SC_LON[0] <= self.longitude <= _SC_LON[1]


def extrair_coordenada(texto: object) -> Coordenada | None:
    """'-26.994307,-48.771248' -> Coordenada. None se o formato ou o intervalo for inválido."""
    if not isinstance(texto, str):
        return None
    m = _RE_COORD.match(texto)
    if not m:
        return None
    lat, lon = Decimal(m.group(1)), Decimal(m.group(2))
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    return Coordenada(lat, lon)


def distancia_m(a: Coordenada, b: Coordenada) -> float:
    """Distância em metros (haversine)."""
    r = 6_371_000.0
    la1, lo1, la2, lo2 = map(math.radians, map(float, (a.latitude, a.longitude, b.latitude, b.longitude)))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def comparar_com_ponto(coleta: Coordenada, ponto: Coordenada | None, tolerancia_m: float) -> str:
    """'sem_coordenada_no_ponto' | 'ok' | 'divergente'."""
    if ponto is None:
        return "sem_coordenada_no_ponto"
    return "ok" if distancia_m(coleta, ponto) <= tolerancia_m else "divergente"
