"""A8 · Correlação entre ensaios da mesma amostra (ex.: DBO ≤ DQO). Ver docs/04-pipeline.md, "Correlação".

Gera avisos na conferência; não muda a conformidade. Só compara resultados na mesma unidade e só aponta violação
quando ela é certa, respeitando "<" e ">": "<2" de DQO não prova nada contra DBO = 1, mas DBO = 5 contra DQO "<2" sim.
As regras ficam em regra_correlacao (lista a confirmar com o IST, pergunta 10).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from pipeline.catalogo import normalizar_analito
from pipeline.numeros import decimal_para_texto_br


@dataclass(frozen=True)
class ResultadoCorrelacao:
    analito: str | None
    parametro: str  # nome para a mensagem
    operador: str | None
    valor: Decimal | None
    id_unidade: int | None


@dataclass(frozen=True)
class Regra:
    analito_menor: str
    analito_maior: str
    descricao: str


def _viola(menor: ResultadoCorrelacao, maior: ResultadoCorrelacao) -> bool:
    """Certeza de que menor > maior. Piso conhecido do menor: '=' ou '>'; teto conhecido do maior: '=' ou '<'."""
    if menor.valor is None or maior.valor is None:
        return False
    if menor.operador not in ("=", ">") or maior.operador not in ("=", "<"):
        return False
    if menor.operador == "=" and maior.operador == "=":
        return menor.valor > maior.valor
    return menor.valor >= maior.valor  # um dos dois é limite aberto: igualdade já é violação


def checar(resultados: Sequence[ResultadoCorrelacao], regras: Sequence[Regra]) -> list[str]:
    por_analito: dict[str, list[ResultadoCorrelacao]] = {}
    for r in resultados:
        if chave := normalizar_analito(r.analito):
            por_analito.setdefault(chave, []).append(r)
    avisos = []
    for regra in regras:
        menores = por_analito.get(normalizar_analito(regra.analito_menor) or "", [])
        maiores = por_analito.get(normalizar_analito(regra.analito_maior) or "", [])
        for a in menores:
            for b in maiores:
                if a.id_unidade == b.id_unidade and _viola(a, b):
                    avisos.append(
                        f"{a.parametro} ({a.operador} {decimal_para_texto_br(a.valor)}) maior que {b.parametro} "
                        f"({b.operador} {decimal_para_texto_br(b.valor)}): "
                        f"{regra.descricao}"
                    )
    return avisos
