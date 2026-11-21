"""Os 16 formatos medidos em tela_amostra_resultado.xlsx + formatos da expedição (docs/04-pipeline.md)."""

from decimal import Decimal

import pytest

from pipeline.valores import interpretar

D = Decimal


@pytest.mark.parametrize(
    ("bruto", "status", "op", "valor", "texto"),
    [
        ("<0,50", "valido", "<", D("0.50"), None),  # 1  <9,9
        (4.61, "valido", "=", D("4.61"), None),  # 2  9.9 (célula numérica)
        (32, "valido", "=", D("32"), None),  # 3  9
        ("<25", "valido", "<", D("25"), None),  # 4  <9
        (" Ausente", "valido", "=", None, "Ausente"),  # 5  Ausente (com espaço)
        (" 1.380,00", "valido", "=", D("1380.00"), None),  # 6  9.9,9
        ("________", "sem_resultado", None, None, None),  # 7  placeholder
        (" 27.000.000", "valido", "=", D("27000000"), None),  # 8  9.9.9
        (" Sim", "valido", "=", None, "Sim"),  # 9  Sim
        (-27.7, "valido", "=", D("-27.7"), None),  # 10 -9.9
        (" 3.360.000.000", "valido", "=", D("3360000000"), None),  # 11 9.9.9.9
        ("Presente", "valido", "=", None, "Presente"),  # 12 Presente
        (" 13.000.000,0", "valido", "=", D("13000000.0"), None),  # 13 9.9.9,9
        (">2.500.000.000", "valido", ">", D("2500000000"), None),  # 14 >9.9.9.9
        ("Resultado na carta controle de SVOC", "nao_analitico", None, None, None),  # 15 QC
        (">128", "valido", ">", D("128"), None),  # 16 >9
        ("<8,00", "valido", "<", D("8.00"), None),  # expedição
        (float("nan"), "vazio", None, None, None),
        (None, "vazio", None, None, None),
        ("S", "nao_reconhecido", None, None, None),  # 8437: tratado pela classificação
        ("-26.994307,-48.771248", "nao_reconhecido", None, None, None),  # 8438: tratado pelas coordenadas
        ("4.61", "nao_reconhecido", None, None, None),  # texto com ponto decimal é ambíguo
        ("abc", "nao_reconhecido", None, None, None),
        ("Não", "valido", "=", None, "Não"),
        ("nao", "valido", "=", None, "Não"),
        ("AUSENTE", "valido", "=", None, "Ausente"),  # sem diferenciar maiúsculas, grava capitalizado
        ("< 0,50", "valido", "<", D("0.50"), None),
        ("", "vazio", None, None, None),
        ("   ", "vazio", None, None, None),
        ("__", "sem_resultado", None, None, None),
        (True, "nao_reconhecido", None, None, None),  # bool é int em Python, mas não é resultado
        (float("inf"), "nao_reconhecido", None, None, None),
        ("<<5", "nao_reconhecido", None, None, None),
        ("<=5", "nao_reconhecido", None, None, None),  # nunca adivinhar
    ],
)
def test_formatos(bruto, status, op, valor, texto):
    r = interpretar(bruto)
    assert (r.status, r.operador, r.valor, r.texto) == (status, op, valor, texto)


def test_guarda_original():
    assert interpretar(" 1.380,00").original == " 1.380,00"


def test_float_sem_erro_binario():
    assert interpretar(0.1).valor + interpretar(0.2).valor == D("0.3")
