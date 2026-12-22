"""Etapa 2 (A1) · Detecção do layout pelo cabeçalho e adaptação para o formato canônico (longo).

Ver docs/04-pipeline.md, "Layouts de entrada". Os adaptadores só remodelam: não convertem datas nem valores
(isso é do esquema e da classificação), para que nada se perca antes da validação.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from decimal import Decimal

import pandas as pd
from openpyxl.workbook.workbook import Workbook

from pipeline.modelos import Aviso
from pipeline.numeros import celula_numerica_para_decimal, texto_br_para_decimal

COLUNAS_CANONICAS = [
    "linha_planilha",
    "codigo_amostra",
    "codigo_externo",
    "descricao_ponto",
    "data_coleta",
    "data_conclusao_amostra",
    "codigo_ensaio",
    "descricao_ensaio",
    "resultado_original",
    "unidade_trabalho",
    "lq",
    "data_inicio_ensaio",
    "data_conclusao_ensaio",
    "status_ultralims",
    "vmp_1",
    "unidade_legis_1",
    "vmp_2",
    "unidade_legis_2",
    "vmp_3",
    "unidade_legis_3",
]

_AMOSTRA_RESULTADO = ("Código Amostra", "Código Amostra Externo", "Data Coleta", "Data Conclusão")
_EXPEDICAO = ("Código Amostra Interno", "Código Ensaio", "Resultado", "Un Med Trab", "VMP", "Un Med Legis")
# colunas da expedição sem uso no MVP: aceitas e ignoradas (não são resultado)
_EXPEDICAO_IGNORADAS = {"Número Proposta", "Id Contrato Externo", "Ensaio Exerc LAP", "Repetido Confirmado"}
_RE_COLUNA_ENSAIO = re.compile(r"^\s*(\d+)\s*-\s?(.*)$")


class LayoutInvalido(ValueError):
    """Mensagem segura para mostrar ao usuário."""


# Tetos de leitura: o arquivo é pequeno em bytes, mas o índice de linha (<row r>) e a coluna da célula (até XFD)
# vêm do próprio XML; sem teto, um .xlsx de poucos KB vira milhões de linhas vazias na memória.
# A maior planilha real vista (amostra/resultado) tem ~700 linhas e ~330 colunas.
LINHAS_MAXIMAS = 50_000
COLUNAS_MAXIMAS = 2_000
CELULAS_MAXIMAS = 5_000_000


def ler_linhas(wb: Workbook) -> list[tuple]:
    """Linhas da primeira aba, sem as linhas totalmente vazias do fim. Recusa planilha acima dos tetos."""
    linhas: list[tuple] = []
    celulas = 0
    for linha in wb.worksheets[0].iter_rows(values_only=True):
        celulas += len(linha)
        if len(linha) > COLUNAS_MAXIMAS:
            raise LayoutInvalido(f"A planilha tem mais de {COLUNAS_MAXIMAS} colunas. Exporte só a tela de resultados.")
        if len(linhas) >= LINHAS_MAXIMAS or celulas > CELULAS_MAXIMAS:
            raise LayoutInvalido(
                f"A planilha passa do limite de {LINHAS_MAXIMAS} linhas ou {CELULAS_MAXIMAS:,} células. "
                "Divida a exportação em arquivos menores.".replace(",", ".")
            )
        linhas.append(linha)
    while linhas and all(c is None for c in linhas[-1]):
        linhas.pop()
    return linhas


def _cabecalho(linha: Sequence[object]) -> list[str]:
    return ["" if c is None else str(c).strip() for c in linha]


def detectar_layout(cabecalho: Iterable[object]) -> str:
    nomes = set(_cabecalho(list(cabecalho)))
    if all(c in nomes for c in _EXPEDICAO):
        return "expedicao"
    if all(c in nomes for c in _AMOSTRA_RESULTADO):
        return "amostra_resultado"
    raise LayoutInvalido(
        "Cabeçalho não reconhecido. Exporte do UltraLIMS a tela 'Amostra × Resultado' ou a 'Expedição'."
    )


def adaptar(linhas: list[tuple]) -> tuple[str, pd.DataFrame, list[Aviso]]:
    """Detecta o layout e devolve (layout, DataFrame canônico, avisos)."""
    if not linhas:
        raise LayoutInvalido("A planilha está vazia.")
    layout = detectar_layout(linhas[0])
    if layout == "expedicao":
        df, avisos = adaptar_expedicao(linhas)
    else:
        df, avisos = adaptar_amostra_resultado(linhas)
    return layout, df, avisos


def _texto(v: object) -> str | None:
    """Célula de identificação/cabeçalho como texto; vazio vira None. Inteiro do Excel não ganha '.0'."""
    if v is None:
        return None
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    s = str(v).strip()
    return s or None


def _lq(v: object) -> Decimal | None:
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return celula_numerica_para_decimal(v)
    try:
        return texto_br_para_decimal(str(v))
    except ValueError:
        return None


def adaptar_amostra_resultado(linhas: list[tuple]) -> tuple[pd.DataFrame, list[Aviso]]:
    """Largo -> longo. Célula vazia = ensaio não pedido para a amostra (descartada); '________' é guardado."""
    cab = _cabecalho(linhas[0])
    idx = {nome: j for j, nome in enumerate(cab) if nome}
    avisos: list[Aviso] = []
    ensaios: list[tuple[int, str, str]] = []
    vistos: set[str] = set()
    for j, nome in enumerate(cab):
        if nome in _AMOSTRA_RESULTADO or not nome:
            continue
        m = _RE_COLUNA_ENSAIO.match(nome)
        if not m:
            avisos.append(Aviso(f"Coluna '{nome}' ignorada: não está no formato 'código - ensaio'."))
            continue
        codigo, descricao = m.group(1), m.group(2).strip()
        if codigo in vistos:
            raise LayoutInvalido(f"O ensaio {codigo} aparece em mais de uma coluna.")
        vistos.add(codigo)
        ensaios.append((j, codigo, descricao))

    registros = []
    for n, linha in enumerate(linhas[1:], start=2):
        if all(c is None for c in linha):
            continue

        def celula(nome: str, linha: tuple = linha) -> object:
            j = idx[nome]
            return linha[j] if j < len(linha) else None

        base = dict.fromkeys(COLUNAS_CANONICAS) | {
            "linha_planilha": n,
            "codigo_amostra": _texto(celula("Código Amostra")),
            "codigo_externo": _texto(celula("Código Amostra Externo")),
            "data_coleta": celula("Data Coleta"),
            "data_conclusao_amostra": celula("Data Conclusão"),
        }
        for j, codigo, descricao in ensaios:
            valor = linha[j] if j < len(linha) else None
            if valor is None or (isinstance(valor, str) and not valor.strip()):
                continue
            registros.append(
                base | {"codigo_ensaio": codigo, "descricao_ensaio": descricao, "resultado_original": valor}
            )
    return pd.DataFrame(registros, columns=COLUNAS_CANONICAS, dtype=object), avisos


def adaptar_expedicao(linhas: list[tuple]) -> tuple[pd.DataFrame, list[Aviso]]:
    """Já é longo: renomeia as colunas. Uma linha por resultado."""
    cab = _cabecalho(linhas[0])
    idx = {nome: j for j, nome in enumerate(cab) if nome}
    conhecidas = {
        "Código Amostra Interno": "codigo_amostra",
        "Código Amostra Externo": "codigo_externo",
        "Descrição Ponto": "descricao_ponto",
        "Código Ensaio": "codigo_ensaio",
        "Descrição Ensaio": "descricao_ensaio",
        "Resultado": "resultado_original",
        "Un Med Trab": "unidade_trabalho",
        "L.Q.": "lq",
        "Data Início Ensaio": "data_inicio_ensaio",
        "Data Conclusão Ensaio": "data_conclusao_ensaio",
        "Status": "status_ultralims",
        "VMP": "vmp_1",
        "Un Med Legis": "unidade_legis_1",
        "VMP 2": "vmp_2",
        "Un Med Legis2": "unidade_legis_2",
        "VMP 3": "vmp_3",
        "Un Med Legis3": "unidade_legis_3",
    }
    avisos = [
        Aviso(f"Coluna '{nome}' ignorada: não é usada pelo sistema.")
        for nome in cab
        if nome and nome not in conhecidas and nome not in _EXPEDICAO_IGNORADAS
    ]
    registros = []
    for n, linha in enumerate(linhas[1:], start=2):
        if all(c is None for c in linha):
            continue
        reg: dict[str, object] = dict.fromkeys(COLUNAS_CANONICAS) | {"linha_planilha": n}
        for nome, coluna in conhecidas.items():
            j = idx.get(nome)
            v = linha[j] if j is not None and j < len(linha) else None
            if coluna == "resultado_original":
                reg[coluna] = v  # o tipo da célula decide a interpretação
            elif coluna == "lq":
                reg[coluna] = _lq(v)
            elif coluna.startswith(("data_", "vmp_")):
                reg[coluna] = v
            else:
                reg[coluna] = _texto(v)
        registros.append(reg)
    return pd.DataFrame(registros, columns=COLUNAS_CANONICAS, dtype=object), avisos
