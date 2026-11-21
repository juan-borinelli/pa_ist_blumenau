"""Etapas 4 e 5 (A3 + A2) · Categoria do ensaio pelo cadastro e interpretação do valor.

Ver docs/04-pipeline.md, "Classificação de ensaios". A categoria vem do cadastro (seed.sql), nunca de código
Python. Ensaios não analíticos não passam pelo interpretador ('S' da foto e 'lat,long' da coordenada).
"""

from __future__ import annotations

from collections.abc import Mapping

import pandas as pd

from pipeline.coordenadas import extrair_coordenada
from pipeline.modelos import Pendencia
from pipeline.valores import interpretar

IGNORADAS = {"administrativo", "controle_qualidade"}


def classificar(df: pd.DataFrame, categorias: Mapping[str, str]) -> tuple[pd.DataFrame, list[Pendencia]]:
    """Acrescenta categoria, status, operador, valor_numerico, valor_texto, latitude e longitude.

    `categorias`: código do ensaio -> categoria (ensaio.categoria). Código ausente = ensaio desconhecido.
    """
    pendencias: list[Pendencia] = []
    linhas = []
    desconhecidos: dict[str, str | None] = {}
    for reg in df.to_dict("records"):
        codigo_ensaio = reg["codigo_ensaio"]
        categoria = categorias.get(codigo_ensaio)
        if categoria is None:
            desconhecidos.setdefault(codigo_ensaio, reg["descricao_ensaio"])
            categoria = "analitico"  # o banco cria o ensaio como pendente_revisao
        original = reg["resultado_original"]
        novo = {
            "ensaio_conhecido": codigo_ensaio in categorias,
            "categoria": categoria,
            "resultado_original": "" if original is None else str(original),
            "operador": None,
            "valor_numerico": None,
            "valor_texto": None,
            "latitude": None,
            "longitude": None,
        }
        if categoria in IGNORADAS:
            novo["status"] = "nao_analitico"
        elif categoria == "metadado_campo":
            novo["status"] = "nao_analitico"
            if coord := extrair_coordenada(original):
                novo["latitude"], novo["longitude"] = coord.latitude, coord.longitude
        else:
            i = interpretar(original)
            # na expedição, célula vazia é ensaio pedido sem resultado (no layout largo ela já foi descartada)
            novo["status"] = "sem_resultado" if i.status == "vazio" else i.status
            novo["operador"], novo["valor_numerico"], novo["valor_texto"] = i.operador, i.valor, i.texto
            if novo["status"] == "nao_reconhecido":
                pendencias.append(
                    Pendencia(
                        "valor_nao_reconhecido",
                        f"Valor '{novo['resultado_original'].strip()}' do ensaio {codigo_ensaio} não reconhecido",
                        reg["codigo_amostra"],
                        codigo_ensaio,
                        novo["resultado_original"],
                    )
                )
            elif novo["status"] == "sem_resultado":
                pendencias.append(
                    Pendencia(
                        "sem_resultado",
                        f"Ensaio {codigo_ensaio} sem resultado",
                        reg["codigo_amostra"],
                        codigo_ensaio,
                        novo["resultado_original"],
                    )
                )
        linhas.append(reg | novo)

    for codigo_ensaio, descricao in desconhecidos.items():
        nome = f" ({descricao})" if descricao else ""
        pendencias.append(
            Pendencia("ensaio_desconhecido", f"Ensaio {codigo_ensaio}{nome} não está cadastrado", None, codigo_ensaio)
        )
    colunas = [*df.columns, "ensaio_conhecido", "categoria", "status", "operador", "valor_numerico", "valor_texto"]
    colunas += ["latitude", "longitude"]
    return pd.DataFrame(linhas, columns=colunas, dtype=object), pendencias
