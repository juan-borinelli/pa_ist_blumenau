"""Exibição em pt-BR: datas dd/mm/aaaa e vírgula decimal (CLAUDE.md, "Estilo")."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from pipeline.numeros import decimal_para_texto_br

FUSO = ZoneInfo("America/Sao_Paulo")


def data_br(valor: object, com_hora: bool = False) -> str:
    """datetime ou texto ISO do banco -> 'dd/mm/aaaa' (no fuso de São Paulo). Vazio vira ''."""
    if valor is None or valor == "":
        return ""
    if isinstance(valor, str):
        valor = datetime.fromisoformat(valor)
    if not isinstance(valor, datetime):
        return str(valor)
    if valor.tzinfo:
        valor = valor.astimezone(FUSO)
    return valor.strftime("%d/%m/%Y %H:%M" if com_hora else "%d/%m/%Y")


def numero_br(valor: object) -> str:
    if valor is None:
        return ""
    if isinstance(valor, Decimal):
        return decimal_para_texto_br(valor)
    return str(valor)


def interpretacao(operador: object, valor: object, texto: object) -> str:
    """'<' + 0,50 -> '< 0,50'; '=' + 7,2 -> '7,2'; texto qualitativo como está."""
    if texto:
        return str(texto)
    if valor is None:
        return ""
    prefixo = f"{operador} " if operador in ("<", ">") else ""
    return prefixo + numero_br(valor)
