"""A2 · Interpretação dos valores de resultado (os 16 formatos do UltraLIMS).

Ver docs/04-pipeline.md, seção "Os 16 formatos de valor".
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from decimal import Decimal

from pipeline.numeros import NUMERO_BR, celula_numerica_para_decimal, texto_br_para_decimal

_RE_COM_OPERADOR = re.compile(rf"^(?P<op>[<>]?)\s*(?P<num>{NUMERO_BR})$")
_QUALITATIVOS = {"ausente": "Ausente", "presente": "Presente", "sim": "Sim", "não": "Não", "nao": "Não"}
_TEXTOS_CONTROLE_QUALIDADE = ("resultado na carta controle",)


@dataclass(frozen=True)
class Interpretacao:
    status: str  # valido | sem_resultado | nao_reconhecido | nao_analitico | vazio
    operador: str | None = None  # '=', '<', '>'
    valor: Decimal | None = None
    texto: str | None = None
    original: str | None = None


def interpretar(valor: object) -> Interpretacao:
    """Converte o valor bruto de uma célula em operador + número ou texto."""
    if valor is None or (isinstance(valor, float) and math.isnan(valor)):
        return Interpretacao(status="vazio")
    if isinstance(valor, bool):  # bool é subclasse de int; não é resultado válido
        return Interpretacao(status="nao_reconhecido", original=str(valor))
    if isinstance(valor, float) and math.isinf(valor):
        return Interpretacao(status="nao_reconhecido", original=str(valor))
    if isinstance(valor, (int, float)):
        return Interpretacao(
            status="valido", operador="=", valor=celula_numerica_para_decimal(valor), original=str(valor)
        )

    original = str(valor)
    v = original.strip()
    if not v:
        return Interpretacao(status="vazio", original=original)
    if set(v) == {"_"}:
        return Interpretacao(status="sem_resultado", original=original)
    if v.lower().startswith(_TEXTOS_CONTROLE_QUALIDADE):
        return Interpretacao(status="nao_analitico", original=original)
    if v.lower() in _QUALITATIVOS:
        return Interpretacao(status="valido", operador="=", texto=_QUALITATIVOS[v.lower()], original=original)

    m = _RE_COM_OPERADOR.match(v)
    if m:
        return Interpretacao(
            status="valido",
            operador=m["op"] or "=",
            valor=texto_br_para_decimal(m["num"]),
            original=original,
        )
    return Interpretacao(status="nao_reconhecido", original=original)
