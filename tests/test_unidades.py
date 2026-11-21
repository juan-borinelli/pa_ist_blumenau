"""Problema 1 · camadas 1 (apelidos) e 2 (conversão aprovada). Ver docs/04-pipeline.md."""

from decimal import Decimal

import pytest

from pipeline.unidades import CatalogoUnidades, chave_unidade

D = Decimal
MG_L, UG_L, ADIM, US_CM = 1, 2, 3, 4


@pytest.mark.parametrize(
    ("sigla", "chave"),
    [
        ("mg/L", "mg/l"),
        ("mg / L", "mg/l"),
        ("µg/L", "µg/l"),  # micro (U+00B5)
        ("μg/L", "µg/l"),  # mu grego (U+03BC) vira micro
        ("µS/cm", "µs/cm"),
        ("µS", "µs"),  # condutância: chave diferente de µS/cm (não juntar sem o IST)
        (None, "adimensional"),
        ("", "adimensional"),
        ("   ", "adimensional"),
        ("-", "-"),  # vira adimensional pelo apelido cadastrado em seed.sql
    ],
)
def test_chave_unidade(sigla, chave):
    assert chave_unidade(sigla) == chave


@pytest.fixture
def catalogo():
    apelidos = {"mg/L": MG_L, "µg/L": UG_L, "ug/L": UG_L, "-": ADIM, "adimensional": ADIM, "µS/cm": US_CM}
    return CatalogoUnidades(
        apelidos={chave_unidade(a): i for a, i in apelidos.items()},
        conversoes={(UG_L, MG_L): D("0.001")},
    )


@pytest.mark.parametrize(
    ("sigla", "id_unidade"),
    [("ug/L", UG_L), ("μg/L", UG_L), ("MG/L", MG_L), ("-", ADIM), (None, ADIM), ("", ADIM), ("µS", None), ("x", None)],
)
def test_resolver(catalogo, sigla, id_unidade):
    assert catalogo.resolver(sigla) == id_unidade


def test_fator(catalogo):
    assert catalogo.fator(MG_L, MG_L) == D(1)
    assert catalogo.fator(UG_L, MG_L) == D("0.001")
    assert catalogo.fator(MG_L, UG_L) is None  # só a conversão cadastrada, sem inverter
    assert catalogo.fator(US_CM, MG_L) is None
