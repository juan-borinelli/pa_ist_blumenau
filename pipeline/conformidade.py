"""A5 · Avaliação de conformidade de um resultado contra um critério.

Ver docs/04-pipeline.md, seção "Avaliação de conformidade".
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from pipeline.unidades import CatalogoUnidades


@dataclass(frozen=True)
class Resultado:
    id_resultado: int
    id_ensaio: int
    operador: str | None  # '=', '<', '>'
    valor: Decimal | None
    texto: str | None
    id_unidade: int | None


@dataclass(frozen=True)
class Criterio:
    id_criterio: int
    id_legislacao: int
    id_classe: int | None
    id_ensaio: int
    id_matriz: int | None
    id_origem: int | None
    id_unidade: int
    tipo_limite: str
    valor_min: Decimal | None = None
    min_estrito: bool = False
    valor_max: Decimal | None = None
    max_estrito: bool = False
    valor_qualitativo: str | None = None
    vigencia_inicio: date = date.min
    vigencia_fim: date | None = None
    ativo: bool = True


@dataclass(frozen=True)
class Avaliacao:
    status: str  # atende | nao_atende | inconclusivo | nao_avaliavel | sem_criterio
    motivo: str = ""
    id_criterio: int | None = None
    fator_conversao: Decimal | None = None


def escolher_criterio(
    criterios: Iterable[Criterio],
    *,
    id_legislacao: int,
    id_classe: int | None,
    id_ensaio: int,
    id_matriz: int | None,
    id_origem: int | None,
    data_coleta: date,
) -> Criterio | None:
    """Critério vigente na data da coleta; o mais específico (matriz e origem > matriz > geral) vence."""
    candidatos = [
        c
        for c in criterios
        if c.ativo
        and c.id_legislacao == id_legislacao
        and c.id_ensaio == id_ensaio
        and c.id_classe == id_classe
        and c.vigencia_inicio <= data_coleta
        and (c.vigencia_fim is None or data_coleta <= c.vigencia_fim)
        and c.id_matriz in (None, id_matriz)
        and c.id_origem in (None, id_origem)
    ]
    if not candidatos:
        return None
    return max(candidatos, key=lambda c: (c.id_matriz is not None, c.id_origem is not None))


def limite_aplicado(crit: Criterio) -> dict[str, object]:
    """Cópia do critério para avaliacao_conformidade.limite_aplicado (jsonb). Decimal vira texto, nunca float."""
    return {
        "id_criterio": crit.id_criterio,
        "tipo_limite": crit.tipo_limite,
        "valor_min": None if crit.valor_min is None else str(crit.valor_min),
        "min_estrito": crit.min_estrito,
        "valor_max": None if crit.valor_max is None else str(crit.valor_max),
        "max_estrito": crit.max_estrito,
        "valor_qualitativo": crit.valor_qualitativo,
        "id_unidade": crit.id_unidade,
        "vigencia_inicio": crit.vigencia_inicio.isoformat(),
        "vigencia_fim": None if crit.vigencia_fim is None else crit.vigencia_fim.isoformat(),
    }


def dentro_do_maximo(op: str, x: Decimal, lim: Decimal, estrito: bool) -> bool | None:
    """True = atende, False = não atende, None = inconclusivo."""
    if op == "=":
        return x < lim if estrito else x <= lim
    if op == "<":  # valor real < x
        return True if x <= lim else None
    if op == ">":  # valor real > x
        return False if x >= lim else None
    raise ValueError(f"Operador inválido: {op!r}")


def dentro_do_minimo(op: str, x: Decimal, lim: Decimal, estrito: bool) -> bool | None:
    if op == "=":
        return x > lim if estrito else x >= lim
    if op == ">":
        return True if x >= lim else None
    if op == "<":
        return False if x <= lim else None
    raise ValueError(f"Operador inválido: {op!r}")


def avaliar(res: Resultado, crit: Criterio | None, unidades: CatalogoUnidades) -> Avaliacao:
    if crit is None:
        return Avaliacao("sem_criterio", "Legislação sem limite para este ensaio")

    if crit.tipo_limite == "composto":
        return Avaliacao("nao_avaliavel", "Limite composto: avaliação manual", crit.id_criterio)

    if crit.tipo_limite == "qualitativo":
        if res.texto is None:  # '<1' contra 'Ausente': não adivinhar
            return Avaliacao("nao_avaliavel", "Resultado numérico com limite qualitativo", crit.id_criterio)
        ok = (res.texto or "").strip().lower() == (crit.valor_qualitativo or "").strip().lower()
        return Avaliacao("atende" if ok else "nao_atende", "", crit.id_criterio)

    if res.texto == "Ausente" and res.valor is None:
        op, x = "=", Decimal(0)  # resposta do IST: Ausente = zero
    else:
        op, x = res.operador, res.valor
    if x is None or op is None:
        return Avaliacao("nao_avaliavel", "Resultado sem valor numérico", crit.id_criterio)

    fator: Decimal | None = Decimal(1)
    if res.id_unidade != crit.id_unidade:
        fator = unidades.fator(res.id_unidade, crit.id_unidade) if res.id_unidade is not None else None
        if fator is None:
            return Avaliacao("nao_avaliavel", "Unidade do ensaio diferente da unidade da legislação", crit.id_criterio)
        x = x * fator

    checagens: list[bool | None] = []
    if crit.valor_max is not None:
        checagens.append(dentro_do_maximo(op, x, crit.valor_max, crit.max_estrito))
    if crit.valor_min is not None:
        checagens.append(dentro_do_minimo(op, x, crit.valor_min, crit.min_estrito))

    fator_gravado = fator if fator != 1 else None
    if False in checagens:
        return Avaliacao("nao_atende", "", crit.id_criterio, fator_gravado)
    if None in checagens:
        return Avaliacao(
            "inconclusivo", "Limite de quantificação acima do limite legal", crit.id_criterio, fator_gravado
        )
    return Avaliacao("atende", "", crit.id_criterio, fator_gravado)
