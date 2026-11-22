"""A5 + A6 · Avaliação de um relatório: cada resultado × cada legislação aplicada, e o parecer sugerido.

Roda ao liberar o lote (UC05) e de novo sempre que o coordenador troca as legislações (UC06). A mesma entrada gera
sempre a mesma saída: `hoje` é parâmetro.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from pipeline import __version__
from pipeline.conformidade import Criterio, Resultado, avaliar, escolher_criterio, limite_aplicado
from pipeline.parecer import ItemParecer, gerar_parecer
from pipeline.unidades import CatalogoUnidades


@dataclass(frozen=True)
class LegislacaoAplicada:
    id_legislacao: int
    id_classe: int | None
    nome: str


@dataclass(frozen=True)
class ResultadoParaAvaliar:
    id_resultado: int
    id_ensaio: int
    parametro: str  # nome do ensaio no relatório
    operador: str | None
    valor: Decimal | None
    texto: str | None
    id_unidade: int | None  # do resultado ou, se vazio, do cadastro do ensaio
    status: str  # status_resultado
    avalia_conformidade: bool


@dataclass(frozen=True)
class AmostraParaAvaliar:
    data_coleta: date | None
    data_conclusao: date | None
    id_matriz: int | None
    id_origem: int | None


@dataclass(frozen=True)
class RelatorioAvaliado:
    avaliacoes: list[dict[str, object]] = field(default_factory=list)  # linhas de avaliacao_conformidade
    parecer_sugerido: str = ""
    parecer_conclusivo: str = "inconclusivo"
    ignorados: int = 0  # resultados que não entram na avaliação (não analíticos ou não revisados no UC10)


def data_de_referencia(amostra: AmostraParaAvaliar, hoje: date) -> tuple[date, str]:
    """Vigência pela data da coleta; sem ela, pela conclusão; sem as duas, por hoje (com aviso no motivo)."""
    if amostra.data_coleta:
        return amostra.data_coleta, ""
    if amostra.data_conclusao:
        return amostra.data_conclusao, "Vigência pela data de conclusão (amostra sem data de coleta). "
    return hoje, "Vigência pela data de hoje (amostra sem data de coleta nem de conclusão). "


def avaliar_relatorio(
    amostra: AmostraParaAvaliar,
    legislacoes: Sequence[LegislacaoAplicada],
    resultados: Sequence[ResultadoParaAvaliar],
    criterios: Sequence[Criterio],
    unidades: CatalogoUnidades,
    hoje: date,
) -> RelatorioAvaliado:
    referencia, aviso_data = data_de_referencia(amostra, hoje)
    avaliaveis = [r for r in resultados if r.status == "valido" and r.avalia_conformidade]
    linhas: list[dict[str, object]] = []
    itens: list[ItemParecer] = []
    for leg in legislacoes:
        for r in avaliaveis:
            crit = escolher_criterio(
                criterios,
                id_legislacao=leg.id_legislacao,
                id_classe=leg.id_classe,
                id_ensaio=r.id_ensaio,
                id_matriz=amostra.id_matriz,
                id_origem=amostra.id_origem,
                data_coleta=referencia,
            )
            res = Resultado(r.id_resultado, r.id_ensaio, r.operador, r.valor, r.texto, r.id_unidade)
            a = avaliar(res, crit, unidades)
            linhas.append(
                {
                    "id_resultado": r.id_resultado,
                    "id_legislacao": leg.id_legislacao,
                    "id_classe": leg.id_classe,
                    "id_criterio": a.id_criterio,
                    "status": a.status,
                    "motivo": ((aviso_data if crit else "") + a.motivo).strip() or None,
                    "limite_aplicado": limite_aplicado(crit) if crit else None,
                    "fator_conversao": None if a.fator_conversao is None else str(a.fator_conversao),
                    "versao_pipeline": __version__,
                }
            )
            itens.append(ItemParecer(r.parametro, leg.nome, a.status))
    texto, conclusivo = gerar_parecer(itens)
    return RelatorioAvaliado(linhas, texto, conclusivo, len(resultados) - len(avaliaveis))
