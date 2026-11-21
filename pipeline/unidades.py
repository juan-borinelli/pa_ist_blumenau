"""Problema 1 · Unidade de trabalho diferente da unidade da legislação.

Camada 1: apelidos (grafias da mesma unidade). Camada 2: conversão aprovada, só para comparar.
Camada 3: sem conversão -> não avaliável (decidido em conformidade.py).
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field
from decimal import Decimal


def chave_unidade(sigla: str | None) -> str:
    """Normaliza a grafia para buscar em unidade_alias: minúsculas, sem espaços, µ unificado."""
    if sigla is None:
        return "adimensional"
    s = unicodedata.normalize("NFC", sigla).replace("μ", "µ").replace(" ", "").lower()
    return s or "adimensional"


@dataclass
class CatalogoUnidades:
    """Espelho em memória de unidade_alias e conversao_unidade (carregado do banco)."""

    apelidos: dict[str, int] = field(default_factory=dict)  # chave_unidade(alias) -> id_unidade
    conversoes: dict[tuple[int, int], Decimal] = field(default_factory=dict)  # (origem, destino) -> fator

    def resolver(self, sigla: str | None) -> int | None:
        return self.apelidos.get(chave_unidade(sigla))

    def fator(self, id_origem: int, id_destino: int) -> Decimal | None:
        """1 se for a mesma unidade; fator cadastrado; ou None se não houver conversão aprovada."""
        if id_origem == id_destino:
            return Decimal(1)
        return self.conversoes.get((id_origem, id_destino))
