from decimal import Decimal

import pytest

from pipeline.numeros import celula_numerica_para_decimal, decimal_para_texto_br, texto_br_para_decimal

D = Decimal


@pytest.mark.parametrize(
    ("texto", "valor"),
    [
        ("0,50", D("0.50")),
        ("25", D("25")),
        ("1.380,00", D("1380.00")),
        ("27.000.000", D("27000000")),
        ("13.000.000,0", D("13000000.0")),
        ("-3,5", D("-3.5")),
        (" 12 ", D("12")),
    ],
)
def test_texto_br(texto, valor):
    assert texto_br_para_decimal(texto) == valor


@pytest.mark.parametrize("texto", ["4.61", "1.38,0", "1,380.00", "1.0000", "abc", "", "1 380"])
def test_texto_br_recusa(texto):
    with pytest.raises(ValueError):
        texto_br_para_decimal(texto)


def test_celula_numerica():
    assert celula_numerica_para_decimal(4.61) == D("4.61")
    assert celula_numerica_para_decimal(32) == D("32")


@pytest.mark.parametrize(
    ("valor", "texto"),
    [
        (D("15.00"), "15,00"),
        (D("0.10"), "0,10"),
        (D("1380.00"), "1.380,00"),
        (D("3360000000"), "3.360.000.000"),
        (D("-27.7"), "-27,7"),
        (D("6"), "6"),
    ],
)
def test_decimal_para_texto_br(valor, texto):
    assert decimal_para_texto_br(valor) == texto
