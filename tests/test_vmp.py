from decimal import Decimal

import pytest

from pipeline.vmp import interpretar_vmp

D = Decimal


@pytest.mark.parametrize(
    ("texto", "tipo", "vmin", "min_est", "vmax", "max_est"),
    [
        ("até 15,00", "maximo", None, False, D("15.00"), False),
        ("até 0,10", "maximo", None, False, D("0.10"), False),
        ("Até 200,00", "maximo", None, False, D("200.00"), False),
        ("de 6,00 a 9,00", "faixa", D("6.00"), False, D("9.00"), False),
        ("entre 5 e 9", "faixa", D("5"), False, D("9"), False),
        ("inferior a 40", "maximo", None, False, D("40"), True),
        ("mínimo de 60", "minimo", D("60"), False, None, False),
        ("superior a 5", "minimo", D("5"), True, None, False),
        ("até 1.000,00", "maximo", None, False, D("1000.00"), False),
    ],
)
def test_limites(texto, tipo, vmin, min_est, vmax, max_est):
    v = interpretar_vmp(texto)
    assert v.situacao == "limite"
    assert (v.tipo_limite, v.valor_min, v.min_estrito, v.valor_max, v.max_estrito) == (
        tipo,
        vmin,
        min_est,
        vmax,
        max_est,
    )


def test_unidade_colada():
    v = interpretar_vmp("até 20 mg/L")
    assert (v.valor_max, v.unidade) == (D("20"), "mg/L")
    assert interpretar_vmp("até 0,10µg/L").unidade == "µg/L"


@pytest.mark.parametrize("texto", ["N.A", "NA", "Não Cadastrado", "", None])
def test_sem_limite(texto):
    assert interpretar_vmp(texto).situacao == "sem_limite"


def test_ausente():
    v = interpretar_vmp("Ausente")
    assert (v.tipo_limite, v.valor_qualitativo) == ("qualitativo", "Ausente")


def test_composto():
    assert interpretar_vmp("Até 120,0mg/L ou remoção de 60%").tipo_limite == "composto"


def test_pa_desconhecido():
    assert interpretar_vmp("PA").situacao == "desconhecido"


@pytest.mark.parametrize("texto", ["qualquer coisa", "de 9 a 6"])
def test_nao_interpretado(texto):
    assert interpretar_vmp(texto).situacao == "nao_interpretado"
