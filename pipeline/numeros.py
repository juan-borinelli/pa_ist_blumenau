"""Conversão de números escritos no padrão brasileiro do UltraLIMS."""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

# Texto: ponto de milhar opcional, vírgula decimal opcional. Ex.: "1.380,00", "27.000.000", "0,50", "25".
NUMERO_BR = r"-?\d{1,3}(?:\.\d{3})+(?:,\d+)?|-?\d+(?:,\d+)?"
_RE_NUMERO_BR = re.compile(rf"^(?:{NUMERO_BR})$")


def texto_br_para_decimal(texto: str) -> Decimal:
    """Converte '1.380,00' em Decimal('1380.00'). Levanta ValueError se não for número BR."""
    t = texto.strip()
    if not _RE_NUMERO_BR.match(t):
        raise ValueError(f"Número em formato não reconhecido: {texto!r}")
    try:
        return Decimal(t.replace(".", "").replace(",", "."))
    except InvalidOperation as exc:  # pragma: no cover - a regex já garante o formato
        raise ValueError(f"Número inválido: {texto!r}") from exc


def celula_numerica_para_decimal(valor: int | float) -> Decimal:
    """Célula numérica do Excel (ponto decimal). str() evita o erro binário do float."""
    return Decimal(str(valor))


def decimal_para_texto_br(valor: Decimal) -> str:
    """Decimal('1380.00') -> '1.380,00'. Mantém as casas decimais do valor."""
    return format(valor, ",f").replace(",", "_").replace(".", ",").replace("_", ".")
