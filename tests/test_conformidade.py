"""Fronteiras do exercício da aula (CONAMA 430, Art. 16) e os casos que os dados reais trazem."""

from datetime import date
from decimal import Decimal

import pytest

from pipeline.conformidade import Criterio, Resultado, avaliar, escolher_criterio
from pipeline.unidades import CatalogoUnidades

D = Decimal
MG_L, UG_L, C, ADIM = 1, 2, 3, 4
UNID = CatalogoUnidades(conversoes={(UG_L, MG_L): D("0.001")})


def crit(tipo="maximo", **kw):
    base = dict(
        id_criterio=1,
        id_legislacao=1,
        id_classe=None,
        id_ensaio=1,
        id_matriz=None,
        id_origem=None,
        id_unidade=MG_L,
        tipo_limite=tipo,
    )
    base.update(kw)
    return Criterio(**base)


def res(op="=", valor=None, texto=None, unidade=MG_L):
    return Resultado(1, 1, op, None if valor is None else D(valor), texto, unidade)


PH = crit("faixa", valor_min=D(5), valor_max=D(9), id_unidade=ADIM)
TEMP = crit(valor_max=D(40), max_estrito=True, id_unidade=C)
OLEO = crit(valor_max=D(20))
ZINCO = crit(valor_max=D("5.0"))


@pytest.mark.parametrize(
    ("criterio", "resultado", "esperado"),
    [
        (PH, res(valor="5.0", unidade=ADIM), "atende"),  # TC-B: fronteira inclusiva
        (PH, res(valor="9.0", unidade=ADIM), "atende"),
        (PH, res(valor="4.8", unidade=ADIM), "nao_atende"),
        (TEMP, res(valor="40.0", unidade=C), "nao_atende"),  # "inferior a 40": 40 não atende
        (TEMP, res(valor="39.9", unidade=C), "atende"),
        (OLEO, res(valor="20.0"), "atende"),  # "até 20": 20 atende
        (OLEO, res(valor="22.5"), "nao_atende"),
        (ZINCO, res(valor="6.1"), "nao_atende"),
        (ZINCO, res("<", "0.50"), "atende"),  # <LQ abaixo do limite
        (crit(valor_max=D("0.05")), res("<", "0.10"), "inconclusivo"),  # LQ acima do limite legal
        (ZINCO, res(">", "5.0"), "nao_atende"),
        (ZINCO, res(">", "2"), "inconclusivo"),
        (ZINCO, res(texto="Ausente"), "atende"),  # Ausente = 0
        (crit("qualitativo", valor_qualitativo="Ausente"), res(texto="Ausente"), "atende"),
        (crit("qualitativo", valor_qualitativo="Ausente"), res(texto="Presente"), "nao_atende"),
        (crit("composto"), res(valor="1"), "nao_avaliavel"),
        (crit(valor_max=D("0.10")), res("<", "8.00", unidade=UG_L), "atende"),  # Trihalometanos com conversão
        (crit(valor_max=D("0.10"), id_unidade=C), res(valor="1", unidade=UG_L), "nao_avaliavel"),  # sem conversão
        (None, res(valor="1"), "sem_criterio"),
    ],
)
def test_avaliar(criterio, resultado, esperado):
    assert avaliar(resultado, criterio, UNID).status == esperado


def test_fator_gravado_na_conversao():
    a = avaliar(res("<", "8.00", unidade=UG_L), crit(valor_max=D("0.10")), UNID)
    assert a.fator_conversao == D("0.001")


def test_escolhe_vigente_na_data_da_coleta_e_mais_especifico():
    antigo = crit(id_criterio=1, valor_max=D(10), vigencia_inicio=date(2020, 1, 1), vigencia_fim=date(2025, 12, 31))
    novo = crit(id_criterio=2, valor_max=D(5), vigencia_inicio=date(2026, 1, 1))
    especifico = crit(id_criterio=3, valor_max=D(3), vigencia_inicio=date(2026, 1, 1), id_matriz=7)
    todos = [antigo, novo, especifico]
    kw = dict(id_legislacao=1, id_classe=None, id_ensaio=1, id_origem=None)
    assert escolher_criterio(todos, id_matriz=None, data_coleta=date(2025, 6, 1), **kw).id_criterio == 1
    assert escolher_criterio(todos, id_matriz=None, data_coleta=date(2026, 6, 1), **kw).id_criterio == 2
    assert escolher_criterio(todos, id_matriz=7, data_coleta=date(2026, 6, 1), **kw).id_criterio == 3
    assert escolher_criterio(todos, id_matriz=None, data_coleta=date(2019, 1, 1), **kw) is None
