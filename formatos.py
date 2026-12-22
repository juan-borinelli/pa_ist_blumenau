"""Exibição em pt-BR: datas dd/mm/aaaa e vírgula decimal (CLAUDE.md, "Estilo")."""

from __future__ import annotations

import re
from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from pipeline.numeros import decimal_para_texto_br

FUSO = ZoneInfo("America/Sao_Paulo")

# Caracteres com significado no Markdown do Streamlit: links, imagens, ênfase, cabeçalho, LaTeX ($) e cor (:red[...])
_MARKDOWN = re.compile(r"([\\`*_{}\[\]()<>#+\-.!|~$:=])")


def texto_literal(valor: object) -> str:
    """Texto vindo de dados (arquivo importado, cadastro) para st.write/st.markdown/st.caption sem virar Markdown.

    O Streamlit já escapa HTML, mas '![x](url)' carregaria uma imagem externa e '[x](url)' viraria link.
    Quebras de linha viram espaço para o texto não abrir lista ou bloco.
    """
    if valor is None:
        return ""
    return _MARKDOWN.sub(r"\\\1", " ".join(str(valor).split()))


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


def numero_calculado_br(valor: Decimal, referencia: Decimal | None = None) -> str:
    """Média, desvio, limite de alerta: arredonda só na exibição, com as casas da medição de referência.

    O cálculo em Decimal guarda até 28 dígitos ('1,2968210510118965'); na tela basta a precisão do
    resultado medido (mínimo 2 casas, máximo 6), para '0,005 mg/L' não virar '0,01'.
    """
    casas = 2
    if referencia is not None and referencia.is_finite():
        casas = min(max(casas, -int(referencia.as_tuple().exponent)), 6)
    return numero_br(valor.quantize(Decimal(1).scaleb(-casas)))


def interpretacao(operador: object, valor: object, texto: object) -> str:
    """'<' + 0,50 -> '< 0,50'; '=' + 7,2 -> '7,2'; texto qualitativo como está."""
    if texto:
        return str(texto)
    if valor is None:
        return ""
    prefixo = f"{operador} " if operador in ("<", ">") else ""
    return prefixo + numero_br(valor)
