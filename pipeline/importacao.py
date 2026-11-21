"""UC02 · Etapas 1 a 6 em memória: do arquivo enviado à prévia mostrada ao técnico (etapa 7).

Nada é gravado aqui. A gravação (etapa 8) fica em repositorio/, depois que o técnico confirma.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Mapping, Set
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal

import pandas as pd

from pipeline import __version__
from pipeline.arquivo import hash_sha256, validar_xlsx
from pipeline.classificacao import classificar
from pipeline.esquema import validar
from pipeline.layouts import adaptar, ler_linhas
from pipeline.modelos import Aviso, LinhaRecusada, Pendencia
from pipeline.unidades import CatalogoUnidades
from pipeline.vinculo import sugerir_ponto


@dataclass(frozen=True)
class CatalogoImportacao:
    """O que a pipeline precisa saber do banco (carregado pelo repositório antes de chamar)."""

    categorias: Mapping[str, str] = field(default_factory=dict)  # codigo_ensaio -> categoria
    aliases_ponto: Mapping[str, int] = field(default_factory=dict)  # ponto_alias
    amostras_aprovadas: Set[str] = frozenset()  # codigo_interno das amostras já aprovadas
    amostras_em_andamento: Mapping[str, str] = field(default_factory=dict)  # codigo_interno -> motivo da recusa
    unidades: CatalogoUnidades = field(default_factory=CatalogoUnidades)  # unidade_alias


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


def preparar_importacao(
    conteudo: bytes,
    nome_arquivo: str,
    catalogo: CatalogoImportacao | Callable[[list[str]], CatalogoImportacao],
) -> Previa:
    """Levanta ArquivoInvalido ou LayoutInvalido (mensagens seguras) quando o arquivo não pode ser lido.

    `catalogo` pode ser uma função dos códigos de amostra do arquivo: o repositório consulta só essas amostras.
    """
    wb = validar_xlsx(conteudo, nome_arquivo)
    try:
        layout, canonico, avisos = adaptar(ler_linhas(wb))
    finally:
        wb.close()
    if callable(catalogo):
        codigos = [c for c in dict.fromkeys(canonico["codigo_amostra"]) if isinstance(c, str)]
        catalogo = catalogo(codigos)
    aceitas, pendencias, recusadas, avisos_esquema = validar(
        canonico, catalogo.amostras_aprovadas, catalogo.amostras_em_andamento
    )
    resultados, pendencias_valores = classificar(aceitas, catalogo.categorias)
    avisos_unidade = _resolver_unidades(resultados, catalogo.unidades)

    amostras = resultados.drop_duplicates("codigo_amostra")[_COLUNAS_AMOSTRA].reset_index(drop=True)
    coordenadas = resultados.dropna(subset=["coordenada"]).drop_duplicates("codigo_amostra")
    por_amostra = dict(zip(coordenadas["codigo_amostra"], coordenadas["coordenada"], strict=True))
    amostras["coordenada_coleta"] = pd.Series(
        [por_amostra.get(c) for c in amostras["codigo_amostra"]], index=amostras.index, dtype=object
    )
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
        avisos=[*avisos, *avisos_esquema, *avisos_unidade],
    )


def _resolver_unidades(resultados: pd.DataFrame, unidades: CatalogoUnidades) -> list[Aviso]:
    """Unidade de trabalho da expedição -> id_unidade pelo apelido. Vazia: o banco usa a do cadastro do ensaio."""
    ids = []
    desconhecidas: dict[str, None] = {}
    for sigla in resultados["unidade_trabalho"]:
        id_unidade = unidades.resolver(sigla) if sigla else None
        if sigla and id_unidade is None:
            desconhecidas[sigla] = None
        ids.append(id_unidade)
    resultados["id_unidade"] = pd.Series(ids, index=resultados.index, dtype=object)
    return [
        Aviso(f"Unidade '{s}' não cadastrada: o resultado fica sem unidade até o cadastro (UC10)")
        for s in desconhecidas
    ]


def _json(v: object) -> object:
    """Valor pronto para jsonb: Decimal vira texto (nunca float), data vira ISO 8601, NaN vira null."""
    if v is None or (isinstance(v, float) and v != v):
        return None
    if isinstance(v, Decimal):
        return str(v)
    if isinstance(v, datetime):
        return v.isoformat()
    return v


def montar_payload(previa: Previa) -> dict[str, object]:
    """Corpo de gravar_lote(jsonb) (migration 0009). Só o que o técnico viu na prévia."""
    r = previa.resultados
    ensaios_novos = r.loc[~r["ensaio_conhecido"].astype(bool), ["codigo_ensaio", "descricao_ensaio"]]
    return {
        "nome_arquivo": previa.nome_arquivo[:255],
        "hash_sha256": previa.hash_sha256,
        "layout": previa.layout,
        "versao_pipeline": previa.versao_pipeline,
        "ensaios_novos": [
            {"codigo_ensaio": c, "descricao": d or ""}
            for c, d in ensaios_novos.drop_duplicates("codigo_ensaio").itertuples(False)
        ],
        "amostras": [
            {
                "codigo_interno": a.codigo_amostra,
                "codigo_externo": _json(a.codigo_externo),
                "descricao_ponto": _json(a.descricao_ponto),
                "data_coleta": _json(a.data_coleta),
                "data_conclusao": _json(a.data_conclusao_amostra),
                "coordenada_coleta": _json(a.coordenada_coleta),
            }
            for a in previa.amostras.itertuples()
        ],
        "resultados": [
            {
                "codigo_amostra": x.codigo_amostra,
                "codigo_ensaio": x.codigo_ensaio,
                "resultado_original": x.resultado_original,
                "operador": _json(x.operador),
                "valor_numerico": _json(x.valor_numerico),
                "valor_texto": _json(x.valor_texto),
                "id_unidade": _json(x.id_unidade),
                "lq": _json(x.lq),
                "data_inicio_ensaio": _json(x.data_inicio_ensaio),
                "data_conclusao_ensaio": _json(x.data_conclusao_ensaio),
                "status": x.status,
            }
            for x in r.itertuples()
        ],
        "pendencias": [
            {
                "tipo": p.tipo,
                "bloqueante": p.bloqueante,
                "nivel_resolucao": p.nivel_resolucao,
                "mensagem": p.mensagem,
                "codigo_amostra": p.codigo_amostra,
                "codigo_ensaio": p.codigo_ensaio,
                "valor_original": p.valor_original,
            }
            for p in previa.pendencias
        ],
    }
