"""A7 · Alerta de desvio histórico e UC08 · tendência. Ver docs/04-pipeline.md, "Desvio histórico (A7)".

Histórico: mesmo ponto + mesmo analito, janela de `desvio_meses`, só resultados "=" (o valor real de "<LQ" e ">" é
desconhecido) na mesma unidade, os `desvio_max_resultados` mais recentes. Alerta se valor > média + k × desvio padrão
(amostral). k = 1,2 até o IST confirmar (pergunta 3). A estatística usa só amostras aprovadas; as que ainda estão em
conferência aparecem no gráfico do UC08, mas não pesam na média nem na tendência (pergunta 14).
"""

from __future__ import annotations

import statistics
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal


@dataclass(frozen=True)
class PontoHistorico:
    data: date
    operador: str | None
    valor: Decimal
    id_unidade: int | None
    aprovada: bool = True


@dataclass(frozen=True)
class ParametrosDesvio:
    k: Decimal = Decimal("1.2")
    meses: int = 6
    maximo: int = 6
    minimo: int = 3

    @property
    def regra(self) -> str:
        return f"média + {self.k} × desvio padrão; {self.meses} meses; últimos {self.maximo}; mínimo {self.minimo}"


@dataclass(frozen=True)
class Alerta:
    n_historico: int
    media: Decimal
    desvio_padrao: Decimal
    limite_alerta: Decimal
    valor: Decimal
    regra: str


def valores_validos(historico: Sequence[PontoHistorico], id_unidade: int | None, maximo: int) -> list[Decimal]:
    """Só '=', aprovadas e mesma unidade; os `maximo` mais recentes (historico vem do mais novo para o mais velho)."""
    return [p.valor for p in historico if p.operador == "=" and p.aprovada and p.id_unidade == id_unidade][:maximo]


def pontos_do_grafico(historico: Sequence[PontoHistorico]) -> list[tuple[date, Decimal, bool]]:
    """(data, valor, aprovada) dos '=' (o valor de '<LQ' e '>' é desconhecido), da coleta mais antiga à mais recente."""
    return sorted((p.data, p.valor, p.aprovada) for p in historico if p.operador == "=")


def serie_para_estatistica(historico: Sequence[PontoHistorico]) -> list[tuple[date, Decimal]]:
    """Só '=' e aprovadas, em ordem de coleta: base da faixa de alerta e da tendência do UC08."""
    return [(d, v) for d, v, aprovada in pontos_do_grafico(historico) if aprovada]


def faixa_de_alerta(valores: Sequence[Decimal], k: Decimal) -> tuple[Decimal, Decimal, Decimal] | None:
    """(média, desvio padrão amostral, limite = média + k × dp). None com menos de 2 valores."""
    if len(valores) < 2:
        return None
    media = sum(valores, Decimal(0)) / len(valores)  # Decimal do início ao fim (fmean daria float)
    dp = statistics.stdev(valores)
    return media, dp, media + k * dp


def alerta_desvio(
    operador: str | None,
    valor: Decimal | None,
    id_unidade: int | None,
    historico: Sequence[PontoHistorico],
    parametros: ParametrosDesvio,
) -> Alerta | None:
    if operador != "=" or valor is None:
        return None
    valores = valores_validos(historico, id_unidade, parametros.maximo)
    if len(valores) < max(parametros.minimo, 2):
        return None
    faixa = faixa_de_alerta(valores, parametros.k)
    assert faixa is not None
    media, dp, limite = faixa
    if valor <= limite:
        return None
    return Alerta(len(valores), media, dp, limite, valor, parametros.regra)


_PROJECAO_MAXIMA_DIAS = 36_500


@dataclass(frozen=True)
class Tendencia:
    inclinacao_por_dia: Decimal
    cruza_limite_em: date | None  # data projetada em que a reta passa o limite máximo
    alerta: bool  # cruza nos próximos `horizonte` dias


def tendencia(
    pontos: Sequence[tuple[date, Decimal]],
    limite_max: Decimal | None,
    hoje: date,
    minimo: int = 5,
    horizonte_dias: int = 90,
) -> Tendencia | None:
    """Regressão linear (mínimos quadrados) valor × dia. None com menos de `minimo` medições ou todas no mesmo dia."""
    if len(pontos) < minimo:
        return None
    origem = min(d for d, _ in pontos)
    xs = [Decimal((d - origem).days) for d, _ in pontos]
    ys = [v for _, v in pontos]
    n = Decimal(len(pontos))
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx == 0:
        return None
    inclinacao = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True)) / sxx
    intercepto = my - inclinacao * mx
    cruza: date | None = None
    if limite_max is not None and inclinacao > 0:
        dias = (limite_max - intercepto) / inclinacao
        # inclinação quase nula projeta o cruzamento para depois do ano 9999 (OverflowError em timedelta/date):
        # além de 100 anos não há cruzamento a mostrar
        if abs(dias) <= _PROJECAO_MAXIMA_DIAS:
            cruza = origem + timedelta(days=int(dias.to_integral_value(rounding="ROUND_CEILING")))
    alerta = cruza is not None and hoje <= cruza <= hoje + timedelta(days=horizonte_dias)
    return Tendencia(inclinacao, cruza, alerta)
