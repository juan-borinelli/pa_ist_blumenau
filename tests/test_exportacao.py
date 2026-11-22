"""UC07 · exportação .xlsx: injeção de fórmula, números como números, datas pt-BR."""

import io
from datetime import date
from decimal import Decimal

import pytest
from openpyxl import load_workbook

from pipeline.exportacao import LinhaParecer, LinhaResultado, gerar_xlsx, sanitizar


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [
        ('=HYPERLINK("http://x")', '\'=HYPERLINK("http://x")'),
        ("+55 47", "'+55 47"),
        ("-teste", "'-teste"),
        ("@SUM(A1)", "'@SUM(A1)"),
        ("\tx", "'\tx"),
        ("\rx", "'\rx"),
        ("<0,50", "<0,50"),
        ("Ausente", "Ausente"),
        ("", ""),
        (Decimal("-27.7"), Decimal("-27.7")),  # número negativo continua número
        (3, 3),
        (None, None),
    ],
)
def test_sanitizar(valor, esperado):
    assert sanitizar(valor) == esperado


def linha(**kw):
    base = dict(
        amostra="70002", codigo_externo="70002.BNU.2026", cliente="Têxtil Exemplo", ponto="Saída da ETE",
        data_coleta=date(2026, 3, 5), codigo_ensaio="48", ensaio="Turbidez", resultado_original="0.35", operador="=",
        valor_numerico=Decimal("0.35"), unidade="NTU", legislacao="CONAMA 430/2011", classe=None, vmp="até 5,00",
        situacao="atende",
    )  # fmt: skip
    return LinhaResultado(**(base | kw))


PARECER = LinhaParecer(
    "70002", None, "=cmd|' /C calc'!A0", "Saída da ETE", date(2026, 3, 5), "CONAMA 430/2011", "favoravel",
    "Os resultados atendem às especificações aplicadas neste documento.", "Gerente", date(2026, 11, 22),
)  # fmt: skip


def abrir(conteudo):
    return load_workbook(io.BytesIO(conteudo))


THM = dict(
    codigo_ensaio="6178",
    ensaio="THM",
    resultado_original="<8,00",
    operador="<",
    valor_numerico=Decimal("8.00"),
    unidade="µg/L",
    situacao="nao_atende",
)
FOTO = dict(
    legislacao=None,
    vmp=None,
    situacao=None,
    codigo_ensaio="8437",
    ensaio="Foto",
    resultado_original="S",
    operador=None,
    valor_numerico=None,
    unidade="",
)


def test_abas_cabecalhos_e_valores():
    wb = abrir(gerar_xlsx([linha(), linha(**THM)], [PARECER]))
    assert wb.sheetnames == ["Resultados", "Pareceres"]
    res = wb["Resultados"]
    assert [c.value for c in res[1]][:4] == ["Amostra", "Código externo", "Cliente", "Ponto"]
    turbidez, thm = [c.value for c in res[2]], [c.value for c in res[3]]
    assert turbidez[4] == "05/03/2026"
    assert turbidez[7] == pytest.approx(0.35) and res.cell(2, 8).data_type == "n"  # número continua número
    assert (thm[7], thm[8], thm[12]) == ("<8,00", "µg/L", "Não atende")  # como o UltraLIMS escreve, unidade do ensaio
    par = [c.value for c in wb["Pareceres"][2]]
    assert (par[6], par[8], par[9]) == ("Favorável", "Gerente", "22/11/2026")


def test_nenhuma_celula_vira_formula():
    maliciosa = linha(
        cliente="=HYPERLINK(\"http://x\",\"clique\")", ponto="@SUM(1)", resultado_original="-1+1", operador=None,
        valor_numerico=None, vmp="+1",
    )  # fmt: skip
    wb = abrir(gerar_xlsx([maliciosa], [PARECER]))
    for ws in wb:
        for row in ws.iter_rows():
            for c in row:
                assert c.data_type != "f", (ws.title, c.coordinate, c.value)
    assert wb["Resultados"]["C2"].value == '\'=HYPERLINK("http://x","clique")'
    assert wb["Pareceres"]["C2"].value.startswith("'=cmd")


def test_ensaio_nao_avaliado():
    wb = abrir(gerar_xlsx([linha(**FOTO)], []))
    assert wb["Resultados"]["M2"].value == "Não avaliado"
    assert wb["Pareceres"].max_row == 1  # só o cabeçalho
