"""Etapa 3 (A1) · Validação do esquema do formato canônico. Ver docs/04-pipeline.md, "Validação de esquema".

Decisões de 21/11/2026 (docs/06-decisoes.md): amostra repetida com cabeçalho diferente e ensaio repetido na mesma
amostra têm as linhas recusadas (não há tipo de pendência para isso no banco); problemas de data viram avisos.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Set
from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd

from pipeline.modelos import Aviso, LinhaRecusada, Pendencia

FUSO = ZoneInfo("America/Sao_Paulo")
_RE_CODIGO_AMOSTRA = re.compile(r"^[0-9]+(/[0-9]{4})?$")
_FORMATOS_DATA = ("%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%d/%m/%Y")
_COLUNAS_DATA = ("data_coleta", "data_conclusao_amostra", "data_inicio_ensaio", "data_conclusao_ensaio")
_CABECALHO_AMOSTRA = ("codigo_externo", "descricao_ponto", "data_coleta", "data_conclusao_amostra")


def codigo_amostra_valido(codigo: object) -> bool:
    """'118420/2025' ou '67634' (mesmo check da coluna amostra.codigo_interno)."""
    return isinstance(codigo, str) and bool(_RE_CODIGO_AMOSTRA.match(codigo))


def converter_data(valor: object) -> datetime | None:
    """'dd/mm/aaaa[ hh:mm[:ss]]' ou célula de data do Excel -> datetime no fuso de São Paulo. Levanta ValueError."""
    if valor is None:
        return None
    if isinstance(valor, datetime):
        return valor if valor.tzinfo else valor.replace(tzinfo=FUSO)
    texto = str(valor).strip()
    if not texto:
        return None
    for formato in _FORMATOS_DATA:
        try:
            return datetime.strptime(texto, formato).replace(tzinfo=FUSO)
        except ValueError:
            continue
    raise ValueError(f"Data em formato não reconhecido: {texto!r}")


def validar(
    df: pd.DataFrame,
    amostras_aprovadas: Set[str] = frozenset(),
    amostras_em_andamento: Mapping[str, str] = {},  # noqa: B006 - só leitura
) -> tuple[pd.DataFrame, list[Pendencia], list[LinhaRecusada], list[Aviso]]:
    """Devolve (linhas aceitas com datas convertidas, pendências, linhas recusadas, avisos).

    `amostras_aprovadas`: viram pendência amostra_ja_aprovada e saem do lote (não podem ser regravadas).
    `amostras_em_andamento`: código -> motivo (em conferência, ou num lote aguardando liberação); linhas recusadas.
    """
    recusadas: list[LinhaRecusada] = []
    avisos: list[Aviso] = []
    pendencias: list[Pendencia] = []
    if df.empty:
        return df.copy(), pendencias, recusadas, avisos

    # 1. código da amostra
    codigo_ok = df["codigo_amostra"].map(codigo_amostra_valido)
    for linha, codigo in df.loc[~codigo_ok, ["linha_planilha", "codigo_amostra"]].drop_duplicates().itertuples(False):
        recusadas.append(LinhaRecusada(linha, f"Código de amostra inválido: {codigo!r}", codigo))
    df = df[codigo_ok]

    # 2. mesma amostra com cabeçalhos diferentes
    cabecalhos = df[["codigo_amostra", *_CABECALHO_AMOSTRA]].astype(str).drop_duplicates()
    conflitantes = set(cabecalhos.loc[cabecalhos["codigo_amostra"].duplicated(), "codigo_amostra"])
    for linha, codigo in (
        df.loc[df["codigo_amostra"].isin(conflitantes), ["linha_planilha", "codigo_amostra"]]
        .drop_duplicates()
        .itertuples(False)
    ):
        recusadas.append(
            LinhaRecusada(linha, f"Amostra {codigo} aparece com dados de cabeçalho diferentes no arquivo", codigo)
        )
    df = df[~df["codigo_amostra"].isin(conflitantes)]

    # 3. mesmo ensaio repetido na mesma amostra
    repetido = df.duplicated(["codigo_amostra", "codigo_ensaio"], keep=False)
    for linha, codigo, ensaio in df.loc[repetido, ["linha_planilha", "codigo_amostra", "codigo_ensaio"]].itertuples(
        False
    ):
        recusadas.append(LinhaRecusada(linha, f"Ensaio {ensaio} repetido na amostra {codigo}", codigo))
    df = df[~repetido]

    # 4. amostras que já existem no banco e não podem ser regravadas
    andamento = df["codigo_amostra"].isin(amostras_em_andamento.keys())
    for linha, codigo in df.loc[andamento, ["linha_planilha", "codigo_amostra"]].drop_duplicates().itertuples(False):
        recusadas.append(LinhaRecusada(linha, f"Amostra {codigo} {amostras_em_andamento[codigo]}", codigo))
    for codigo in dict.fromkeys(df.loc[df["codigo_amostra"].isin(amostras_aprovadas), "codigo_amostra"]):
        pendencias.append(
            Pendencia("amostra_ja_aprovada", f"Amostra {codigo} já foi aprovada e não pode ser reimportada", codigo)
        )
    df = df[~andamento & ~df["codigo_amostra"].isin(amostras_aprovadas)].copy()

    # 5. datas
    for coluna in _COLUNAS_DATA:
        convertidas = []
        for codigo, valor in zip(df["codigo_amostra"], df[coluna], strict=True):
            try:
                convertidas.append(converter_data(valor))
            except ValueError:
                avisos.append(Aviso(f"Data inválida em {coluna.replace('_', ' ')}: {valor!r}", codigo))
                convertidas.append(None)
        df[coluna] = pd.Series(convertidas, index=df.index, dtype=object)
    avisos = list(dict.fromkeys(avisos))  # a mesma data inválida se repete em cada ensaio da amostra

    # 6. coerência por amostra
    por_amostra = df.drop_duplicates("codigo_amostra")
    for codigo, coleta, conclusao in por_amostra[
        ["codigo_amostra", "data_coleta", "data_conclusao_amostra"]
    ].itertuples(False):
        if coleta is not None and conclusao is not None and conclusao < coleta:
            avisos.append(Aviso("Data de conclusão anterior à data de coleta", codigo))
        if coleta is not None and "/" in codigo and codigo.split("/")[1] != str(coleta.year):
            avisos.append(Aviso(f"Ano do código diferente do ano da coleta ({coleta.year})", codigo))
    return df, pendencias, recusadas, avisos
