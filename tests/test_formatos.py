from decimal import Decimal

from formatos import numero_calculado_br


def test_limite_de_alerta_sem_casas_demais():
    # caso visto na conferência: '1,2968210510118965'
    assert numero_calculado_br(Decimal("1.2968210510118965"), Decimal("3")) == "1,30"


def test_usa_as_casas_da_medicao():
    assert numero_calculado_br(Decimal("0.0051234"), Decimal("0.008")) == "0,005"


def test_minimo_duas_e_maximo_seis_casas():
    assert numero_calculado_br(Decimal("12.3456"), None) == "12,35"
    assert numero_calculado_br(Decimal("0.123456789"), Decimal("0.000000001")) == "0,123457"


def test_milhar_e_referencia_com_expoente_positivo():
    assert numero_calculado_br(Decimal("27000.456"), Decimal("2.7E+4")) == "27.000,46"
