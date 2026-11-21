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
        ("≤ 15,00", "maximo", None, False, D("15.00"), False),
        ("<= 15", "maximo", None, False, D("15"), False),
        ("< 40", "maximo", None, False, D("40"), True),
        ("menor que 40", "maximo", None, False, D("40"), True),
        ("de 6,00 até 9,00", "faixa", D("6.00"), False, D("9.00"), False),
        ("no mínimo 5", "minimo", D("5"), False, None, False),
        ("≥ 5", "minimo", D("5"), False, None, False),
        (">= 5", "minimo", D("5"), False, None, False),
        ("maior que 5", "minimo", D("5"), True, None, False),
        ("> 5", "minimo", D("5"), True, None, False),
        ("  até   15,00  ", "maximo", None, False, D("15.00"), False),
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
    assert interpretar_vmp("de 6,00 a 9,00").unidade is None
    assert interpretar_vmp("inferior a 40 °C").unidade == "°C"


def test_unidade_com_digitos():
    v = interpretar_vmp("até 1.000 NMP/100mL")
    assert (v.valor_max, v.unidade) == (D("1000"), "NMP/100mL")


@pytest.mark.parametrize(
    ("texto", "descricao"),
    [
        ("até 15,00", "máximo v ≤ 15,00"),
        ("inferior a 40", "máximo v < 40"),
        ("de 6,00 a 9,00", "faixa 6,00 ≤ v ≤ 9,00"),
        ("mínimo de 1.000", "mínimo v ≥ 1.000"),
        ("Ausente", "qualitativo = Ausente"),
        ("N.A", "sem limite"),
    ],
)
def test_descricao_em_pt_br(texto, descricao):
    assert interpretar_vmp(texto).descricao() == descricao


def test_guarda_texto_original():
    assert interpretar_vmp(" Até 200,00 ").texto == "Até 200,00"


@pytest.mark.parametrize("texto", ["N.A", "N.A.", "NA", "N/A", "Não Cadastrado", "não aplicável", "", "   ", None])
def test_sem_limite(texto):
    assert interpretar_vmp(texto).situacao == "sem_limite"


@pytest.mark.parametrize("texto", ["Ausente", "ausência", "AUSENTE"])
def test_ausente(texto):
    v = interpretar_vmp(texto)
    assert (v.tipo_limite, v.valor_qualitativo) == ("qualitativo", "Ausente")


def test_composto():
    assert interpretar_vmp("Até 120,0mg/L ou remoção de 60%").tipo_limite == "composto"


def test_pa_desconhecido():
    assert interpretar_vmp("PA").situacao == "desconhecido"


@pytest.mark.parametrize("texto", ["qualquer coisa", "de 9 a 6", "até 4.61", "até", "15,00"])
def test_nao_interpretado(texto):
    assert interpretar_vmp(texto).situacao == "nao_interpretado"
