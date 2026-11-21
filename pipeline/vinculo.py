"""Etapa 6 · Sugestão de ponto de coleta para a amostra. Ver docs/04-pipeline.md, "Vínculo amostra → cliente e ponto".

A sugestão nunca é aplicada sozinha: o técnico confirma no painel (UC03) e o banco grava com vincular_amostras().
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping


def normalizar_texto_ponto(texto: str | None) -> str | None:
    """Chave de ponto_alias: minúsculas, sem acento, espaços simples, até 200 caracteres."""
    if not texto:
        return None
    sem_acento = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    chave = re.sub(r"\s+", " ", sem_acento).strip().lower()[:200]
    return chave or None


def sugerir_ponto(descricao_ponto: str | None, aliases: Mapping[str, int]) -> int | None:
    """id_ponto_coleta já visto para este texto, ou None. `aliases` = ponto_alias (texto_normalizado -> id)."""
    chave = normalizar_texto_ponto(descricao_ponto)
    return aliases.get(chave) if chave else None
