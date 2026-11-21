"""UC02 · Etapas 1 a 6 em memória: do arquivo enviado à prévia mostrada ao técnico (etapa 7).

Nada é gravado aqui. A gravação (etapa 8) fica em repositorio/, depois que o técnico confirma.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Set
from dataclasses import dataclass, field

import pandas as pd

from pipeline import __version__
from pipeline.arquivo import hash_sha256, validar_xlsx
from pipeline.classificacao import classificar
from pipeline.esquema import validar
from pipeline.layouts import adaptar, ler_linhas
from pipeline.modelos import Aviso, LinhaRecusada, Pendencia
from pipeline.vinculo import sugerir_ponto


@dataclass(frozen=True)
class CatalogoImportacao:
    """O que a pipeline precisa saber do banco (carregado pelo repositório antes de chamar)."""

    categorias: Mapping[str, str] = field(default_factory=dict)  # codigo_ensaio -> categoria
    aliases_ponto: Mapping[str, int] = field(default_factory=dict)  # ponto_alias
    amostras_aprovadas: Set[str] = frozenset()  # codigo_interno das amostras já aprovadas


@dataclass(frozen=True)
class Previa:
    nome_arquivo: str
    hash_sha256: str
    layout: str
    versao_pipeline: str
    resultados: pd.DataFrame  # uma linha por resultado, formato canônico + interpretação
    amostras: pd.DataFrame  # uma linha por amostra, com o ponto sugerido
    pendencias: list[Pendencia]
    recusadas: list[LinhaRecusada]
    avisos: list[Aviso]

    @property
    def contagem_status(self) -> dict[str, int]:
        return dict(Counter(self.resultados["status"])) if not self.resultados.empty else {}

    @property
    def bloqueantes(self) -> int:
        return sum(p.bloqueante for p in self.pendencias)


_COLUNAS_AMOSTRA = ["codigo_amostra", "codigo_externo", "descricao_ponto", "data_coleta", "data_conclusao_amostra"]


def preparar_importacao(conteudo: bytes, nome_arquivo: str, catalogo: CatalogoImportacao) -> Previa:
    """Levanta ArquivoInvalido ou LayoutInvalido (mensagens seguras) quando o arquivo não pode ser lido."""
    wb = validar_xlsx(conteudo, nome_arquivo)
    try:
        layout, canonico, avisos = adaptar(ler_linhas(wb))
    finally:
        wb.close()
    aceitas, pendencias, recusadas, avisos_esquema = validar(canonico, catalogo.amostras_aprovadas)
    resultados, pendencias_valores = classificar(aceitas, catalogo.categorias)

    amostras = resultados.drop_duplicates("codigo_amostra")[_COLUNAS_AMOSTRA].reset_index(drop=True)
    sugeridos = [sugerir_ponto(d, catalogo.aliases_ponto) for d in amostras["descricao_ponto"]]
    amostras["id_ponto_sugerido"] = pd.Series(sugeridos, index=amostras.index, dtype=object)
    sem_ponto = [
        Pendencia("amostra_sem_ponto", f"Amostra {codigo} sem cliente e ponto de coleta", codigo)
        for codigo in amostras["codigo_amostra"]
    ]
    return Previa(
        nome_arquivo=nome_arquivo,
        hash_sha256=hash_sha256(conteudo),
        layout=layout,
        versao_pipeline=__version__,
        resultados=resultados,
        amostras=amostras,
        pendencias=[*pendencias, *sem_ponto, *pendencias_valores],
        recusadas=recusadas,
        avisos=[*avisos, *avisos_esquema],
    )
