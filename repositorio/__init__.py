"""Acesso ao Supabase com o cliente da sessão (chave publishable + token do usuário). RLS vale sempre."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from typing import Any

from postgrest.exceptions import APIError

PAGINA = 1000  # limite padrão de linhas do PostgREST


class ErroNegocio(Exception):
    """Regra do banco violada (raise exception nas nossas funções): a mensagem pode ir para a tela."""


def executar(consulta: Any) -> Any:
    """Executa e converte erro de regra (P0001, escrito por nós em SQL) e duplicidade em ErroNegocio."""
    try:
        return consulta.execute()
    except APIError as e:
        if e.code == "P0001" and e.message:
            raise ErroNegocio(e.message) from e
        if e.code == "23505":  # unique_violation: a mensagem do Postgres traz o valor; não repassar
            raise ErroNegocio("Já existe um cadastro com esse valor.") from e
        if e.code == "23P01":  # exclusion_violation: critério com vigência sobreposta (0003)
            raise ErroNegocio(
                "Já existe critério ativo para esta legislação, classe, ensaio, matriz e origem nesse período. "
                "Use 'Nova versão' ou encerre a vigência do atual."
            ) from e
        raise


def todas_as_linhas(montar: Any) -> list[dict[str, Any]]:
    """Lê uma tabela inteira em páginas. `montar()` devolve a consulta sem .range()."""
    linhas: list[dict[str, Any]] = []
    inicio = 0
    while True:
        pagina = montar().range(inicio, inicio + PAGINA - 1).execute().data
        linhas.extend(pagina)
        if len(pagina) < PAGINA:
            return linhas
        inicio += PAGINA


def em_blocos(itens: Sequence[str], tamanho: int = 150) -> Iterator[Sequence[str]]:
    for i in range(0, len(itens), tamanho):
        yield itens[i : i + tamanho]
