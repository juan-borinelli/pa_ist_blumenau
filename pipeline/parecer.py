"""A6 · Parecer sugerido a partir das avaliações do relatório. Ver docs/04-pipeline.md, "Parecer sugerido".

Padrão único para todas as classes (resposta do IST), com as exceções por legislação. O coordenador revisa
(UC06) e o Gerente decide o texto final (UC11).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

TEXTO_ATENDE = "Os resultados atendem às especificações aplicadas neste documento."
TEXTO_SEM_CRITERIO = (
    "Nenhum parâmetro deste documento tem critério nas legislações aplicadas; a conformidade não pôde ser avaliada."
)


@dataclass(frozen=True)
class ItemParecer:
    parametro: str  # nome do ensaio como sai no relatório
    legislacao: str  # nome da legislação
    status: str  # atende | nao_atende | inconclusivo | nao_avaliavel | sem_criterio


def _juntar(itens: list[str]) -> str:
    """['a'] -> 'a'; ['a', 'b'] -> 'a e b'; ['a', 'b', 'c'] -> 'a, b e c'."""
    return itens[0] if len(itens) == 1 else ", ".join(itens[:-1]) + " e " + itens[-1]


def _por_legislacao(itens: list[ItemParecer]) -> tuple[int, str]:
    """('DBO e Zinco (CONAMA 430/2011)', 'Cor (Portaria 888)') -> (3, 'DBO e Zinco (CONAMA 430/2011) e Cor (...)')."""
    grupos: dict[str, list[str]] = {}
    for i in itens:
        nomes = grupos.setdefault(i.legislacao, [])
        if i.parametro not in nomes:
            nomes.append(i.parametro)
    total = sum(len(n) for n in grupos.values())
    return total, _juntar([f"{_juntar(nomes)} ({leg})" for leg, nomes in grupos.items()])


def gerar_parecer(itens: Iterable[ItemParecer]) -> tuple[str, str]:
    """Devolve (texto sugerido, parecer_conclusivo: favoravel | desfavoravel | inconclusivo)."""
    itens = list(itens)
    avaliados = [i for i in itens if i.status != "sem_criterio"]
    if not avaliados:
        return TEXTO_SEM_CRITERIO, "inconclusivo"

    reprovados = [i for i in avaliados if i.status == "nao_atende"]
    pendentes = [i for i in avaliados if i.status in ("inconclusivo", "nao_avaliavel")]

    texto = TEXTO_ATENDE
    if reprovados:
        n, lista = _por_legislacao(reprovados)
        texto = f"{TEXTO_ATENDE[:-1]}, exceto para {'o parâmetro' if n == 1 else 'os parâmetros'} {lista}."
    if pendentes:
        n, lista = _por_legislacao(pendentes)
        if n == 1:
            texto += f" O parâmetro {lista} não pôde ser avaliado automaticamente."
        else:
            texto += f" Os parâmetros {lista} não puderam ser avaliados automaticamente."

    if reprovados:
        conclusivo = "desfavoravel"
    elif pendentes:
        conclusivo = "inconclusivo"
    else:
        conclusivo = "favoravel"
    return texto, conclusivo
