"""Planilhas SINTÉTICAS com a estrutura das exportações do UltraLIMS (nenhum dado real do IST).

Reproduzem os cabeçalhos, os tipos de célula e os 16 formatos de valor de docs/04-pipeline.md, com amostras,
datas, pontos e valores inventados. Geradas em memória: nenhum .xlsx entra no repositório.

Para gerar arquivos de demonstração (ex.: testar o upload no app):
    uv run python -m tests.fixtures.planilhas <pasta>
"""

from __future__ import annotations

import io
import sys
from pathlib import Path

from openpyxl import Workbook

CABECALHO_AMOSTRA_RESULTADO = [
    "Código Amostra",
    "Código Amostra Externo",
    "Data Coleta",
    "Data Conclusão",
    "91 - Surfactantes",
    "326 - Alcal A32",
    "334 - Ident A32",
    "92 - DBO por trak",
    "132 - Coli. Termo (UFC)",
    "112 - OGV",
    "784 - Materiais Flutuantes",
    "16307 - Controle de qualidade SVOC",
    "4329 - ",
    "145 - Toxicidade aguda com Vibrio fischeri",
    "15970 - E. coli (NMP)",
    "794 - pH",
    "793 - pH",
    "3586 - ",
]


def linhas_amostra_resultado() -> list[list[object]]:
    """Layout largo: 1 linha por amostra. None = ensaio não pedido. Cobre os 16 formatos (ver comentários)."""
    n = None
    return [
        CABECALHO_AMOSTRA_RESULTADO,
        # amostra            externo              coleta                 conclusão
        ["90001/2026", "90001.BNU.2026", "02/03/2026 09:15:00", "10/03/2026 17:40:00",
         0.12, "<0,50", " Sim", 32, " 27.000.000", "<25", " Ausente", n, n, n, n, 4.61, n, -27.7],
        #    #2 9.9  #1     #9    #3  #8            #4     #5
        ["90002/2026", "90002.BNU.2026", "03/03/2026 08:00:00", "11/03/2026 16:00:00",
         n, "<0,50", n, " 1.380,00", " 3.360.000.000", n, "Presente", n, "________", ">128", " 13.000.000,0",
         n, 7.0, n],
        #                    #6           #11                   #12        #7          #16     #13
        ["90003/2026", "90003.BNU.2026", "04/03/2026 10:30:00", "12/03/2026 15:00:00",
         n, n, n, n, ">2.500.000.000", n, n, "Resultado na carta controle de SVOC", n, n, n, n, n, n],
        #                #14              #15
    ]  # fmt: skip


CABECALHO_EXPEDICAO = [
    "Código Amostra Interno",
    "Código Amostra Externo",
    "Descrição Ponto",
    "Número Proposta",
    "Id Contrato Externo",
    "Código Ensaio",
    "Descrição Ensaio",
    "Resultado",
    "Un Med Trab",
    "VMP",
    "Un Med Legis",
    "VMP 2",
    "Un Med Legis2",
    "Ensaio Exerc LAP",
    "L.Q.",
    "Repetido Confirmado",
    "Data Início Ensaio",
    "Data Conclusão Ensaio",
    "Status",
    "VMP 3",
    "Un Med Legis3",
]


def _exp(amostra, ponto, codigo, descricao, resultado, un_trab, vmp, un_legis, lq):
    return [
        amostra, f"{amostra}.BNU.2026", ponto, "/", None, codigo, descricao, resultado, un_trab, vmp, un_legis,
        "N.A", un_legis, "Não", lq, None, "05/03/2026", "09/03/2026", "Conferido", "N.A", un_legis,
    ]  # fmt: skip


def linhas_expedicao() -> list[list[object]]:
    """Layout longo: 1 linha por resultado. Código da amostra vem como número inteiro; unidade vazia como '  '."""
    a, b = "Ponto Fictício A (Saída)", "Poço Exemplo B"
    return [
        CABECALHO_EXPEDICAO,
        _exp(70001, a, 16, "Cor Aparente ", 5.0, "Pt/Co", "até 15,0", "Pt/Co", 5),
        _exp(70001, a, 6178, "Trihalometanos", "<8,00", "µg/L", "até 0,10", "mg/L", 8),  # problema 1
        _exp(70001, a, 793, "pH", 7.2, "-", "de 6,00 a 9,00", "", None),
        _exp(70001, a, 782, "Condutividade", 120.5, "µS", "N.A", "µS/cm", 1),  # µS × µS/cm
        _exp(70001, a, 8437, "Registro fotográfico", "S", "  ", "N.A", "", None),
        _exp(70001, a, 8438, "Coordenadas geográficas", "-26.900000,-49.070000", "  ", "N.A", "", None),  # problema 3
        _exp(70002, b, 16, "Cor Aparente ", "<5,0", "Pt/Co", "até 15,0", "Pt/Co", 5),
        _exp(70002, b, 48, "Turbidez", 0.35, "NTU", "até 5,00", "NTU", 0.05),
        _exp(70002, b, 8437, "Registro fotográfico", "S", "  ", "N.A", "", None),
    ]


def linhas_historico() -> list[list[object]]:
    """Layout largo com 6 coletas mensais do mesmo ensaio (48 Turbidez): a última sai da faixa de alerta (A7).

    Depois de vincular todas ao mesmo ponto e liberar, a amostra de junho gera alerta de desvio e o UC08 mostra a
    tendência (6 medições).
    """
    valores = [1.0, 1.3, 1.1, 1.2, 1.2, 3.0]
    return [
        ["Código Amostra", "Código Amostra Externo", "Data Coleta", "Data Conclusão", "48 - Turbidez"],
        *[
            [
                f"9100{i + 1}/2026",
                f"9100{i + 1}.BNU.2026",
                f"10/0{i + 1}/2026 09:00:00",
                f"15/0{i + 1}/2026 17:00:00",
                v,
            ]
            for i, v in enumerate(valores)
        ],
    ]


def historico_xlsx() -> bytes:
    return planilha_xlsx(linhas_historico())


def planilha_xlsx(linhas: list[list[object]]) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Worksheet"
    for linha in linhas:
        ws.append(linha)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def amostra_resultado_xlsx() -> bytes:
    return planilha_xlsx(linhas_amostra_resultado())


def expedicao_xlsx() -> bytes:
    return planilha_xlsx(linhas_expedicao())


if __name__ == "__main__":
    pasta = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / "demo_amostra_resultado.xlsx").write_bytes(amostra_resultado_xlsx())
    (pasta / "demo_expedicao.xlsx").write_bytes(expedicao_xlsx())
    (pasta / "demo_historico.xlsx").write_bytes(historico_xlsx())
    print(f"Planilhas sintéticas gravadas em {pasta}/")
