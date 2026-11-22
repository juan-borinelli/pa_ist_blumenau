"""UC07 · Exportação do relatório de conformidade em .xlsx (para levar ao UltraLIMS/PRL).

Regras (docs/05-seguranca.md): texto que começa com = + - @ tab ou CR recebe "'" na frente (o openpyxl transforma
texto iniciado por "=" em fórmula); números continuam números. Datas em dd/mm/aaaa, unidades do cadastro do ensaio.
"""

from __future__ import annotations

import io
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter

_PERIGOSOS = ("=", "+", "-", "@", "\t", "\r")
ROTULO_STATUS = {
    "atende": "Atende",
    "nao_atende": "Não atende",
    "inconclusivo": "Inconclusivo",
    "nao_avaliavel": "Não avaliável",
    "sem_criterio": "Sem critério",
}
ROTULO_CONCLUSIVO = {"favoravel": "Favorável", "desfavoravel": "Desfavorável", "inconclusivo": "Inconclusivo"}


def sanitizar(valor: object) -> object:
    """Injeção de fórmula: só texto é tocado; número, data e vazio passam como estão."""
    if isinstance(valor, str) and valor.startswith(_PERIGOSOS):
        return "'" + valor
    return valor


@dataclass(frozen=True)
class LinhaResultado:
    amostra: str
    codigo_externo: str | None
    cliente: str
    ponto: str
    data_coleta: date | None
    codigo_ensaio: str
    ensaio: str
    resultado_original: str
    operador: str | None
    valor_numerico: Decimal | None
    unidade: str
    legislacao: str | None
    classe: str | None
    vmp: str | None
    situacao: str | None  # status da avaliação; None = ensaio não avaliado


@dataclass(frozen=True)
class LinhaParecer:
    amostra: str
    codigo_externo: str | None
    cliente: str
    ponto: str
    data_coleta: date | None
    legislacoes: str
    conclusao: str | None
    parecer: str
    aprovado_por: str
    aprovado_em: date | None


def _resultado(linha: LinhaResultado) -> object:
    """'=' com número vira célula numérica; '<0,50', 'Ausente' etc. ficam como o UltraLIMS escreveu."""
    if linha.operador == "=" and linha.valor_numerico is not None:
        return linha.valor_numerico
    return linha.resultado_original


def _data(d: date | None) -> str:
    return d.strftime("%d/%m/%Y") if d else ""


def _aba(wb: Workbook, titulo: str, cabecalho: list[str], linhas: list[list[object]], primeira: bool) -> None:
    ws = wb.active if primeira else wb.create_sheet()
    ws.title = titulo
    ws.append(cabecalho)
    for celula in ws[1]:
        celula.font = Font(bold=True)
    for linha in linhas:
        ws.append([sanitizar(v) for v in linha])
    ws.freeze_panes = "A2"
    for i, nome in enumerate(cabecalho, start=1):
        maior = max([len(str(nome)), *(len(str(linha[i - 1] or "")) for linha in linhas)])
        ws.column_dimensions[get_column_letter(i)].width = min(max(10, maior + 2), 80)


def gerar_xlsx(resultados: Sequence[LinhaResultado], pareceres: Sequence[LinhaParecer]) -> bytes:
    wb = Workbook()
    _aba(
        wb,
        "Resultados",
        ["Amostra", "Código externo", "Cliente", "Ponto", "Data da coleta", "Código do ensaio", "Ensaio",
         "Resultado", "Unidade", "Legislação", "Classe", "VMP", "Situação"],
        [
            [r.amostra, r.codigo_externo or "", r.cliente, r.ponto, _data(r.data_coleta), r.codigo_ensaio, r.ensaio,
             _resultado(r), r.unidade, r.legislacao or "", r.classe or "", r.vmp or "",
             ROTULO_STATUS.get(r.situacao, "Não avaliado") if r.legislacao else "Não avaliado"]
            for r in resultados
        ],
        primeira=True,
    )  # fmt: skip
    _aba(
        wb,
        "Pareceres",
        ["Amostra", "Código externo", "Cliente", "Ponto", "Data da coleta", "Legislações", "Conclusão", "Parecer",
         "Aprovado por", "Aprovado em"],
        [
            [p.amostra, p.codigo_externo or "", p.cliente, p.ponto, _data(p.data_coleta), p.legislacoes,
             ROTULO_CONCLUSIVO.get(p.conclusao or "", ""), p.parecer, p.aprovado_por, _data(p.aprovado_em)]
            for p in pareceres
        ],
        primeira=False,
    )  # fmt: skip
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
