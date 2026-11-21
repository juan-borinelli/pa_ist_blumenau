"""Fronteiras do exercício da aula (CONAMA 430, Art. 16) e os casos que os dados reais trazem."""

import json
from datetime import date
from decimal import Decimal

import pytest

from pipeline.conformidade import Criterio, Resultado, avaliar, escolher_criterio, limite_aplicado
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
        # máximo com operadores, na fronteira
        (ZINCO, res("<", "5.0"), "atende"),  # <LQ igual ao limite: valor real abaixo
        (ZINCO, res("<", "5.1"), "inconclusivo"),
        (TEMP, res("<", "40", unidade=C), "atende"),  # "inferior a 40" e resultado <40
        (TEMP, res(">", "39", unidade=C), "inconclusivo"),
        # mínimo
        (crit("minimo", valor_min=D(5)), res(valor="5"), "atende"),
        (crit("minimo", valor_min=D(5)), res(valor="4.9"), "nao_atende"),
        (crit("minimo", valor_min=D(5), min_estrito=True), res(valor="5"), "nao_atende"),
        (crit("minimo", valor_min=D(5)), res(">", "5"), "atende"),
        (crit("minimo", valor_min=D(5)), res(">", "4"), "inconclusivo"),
        (crit("minimo", valor_min=D(5)), res("<", "5"), "nao_atende"),
        (crit("minimo", valor_min=D(5)), res("<", "6"), "inconclusivo"),
        (crit("minimo", valor_min=D(5)), res(texto="Ausente"), "nao_atende"),  # Ausente = 0
        # faixa com operador
        (PH, res("<", "4", unidade=ADIM), "nao_atende"),
        (PH, res("<", "7", unidade=ADIM), "inconclusivo"),  # pode estar abaixo de 5
        # qualitativos
        (crit("qualitativo", valor_qualitativo="Ausente"), res(texto="ausente"), "atende"),
        (crit("qualitativo", valor_qualitativo="Ausente"), res("<", "1"), "nao_avaliavel"),  # não adivinhar
        (ZINCO, res(texto="Presente"), "nao_avaliavel"),  # texto contra limite numérico
        (ZINCO, res(texto="Sim"), "nao_avaliavel"),
        # unidades
        (crit(valor_max=D("0.10")), res(valor="100", unidade=UG_L), "atende"),  # 0,100 mg/L: fronteira
        (crit(valor_max=D("0.10")), res(valor="100.1", unidade=UG_L), "nao_atende"),
        (crit(valor_max=D("0.10")), res(valor="0.05", unidade=None), "nao_avaliavel"),  # unidade não resolvida
    ],
)
def test_avaliar(criterio, resultado, esperado):
    assert avaliar(resultado, criterio, UNID).status == esperado


def test_fator_gravado_na_conversao():
    a = avaliar(res("<", "8.00", unidade=UG_L), crit(valor_max=D("0.10")), UNID)
    assert a.fator_conversao == D("0.001")
    assert avaliar(res(valor="0.05"), crit(valor_max=D("0.10")), UNID).fator_conversao is None


def test_motivo_e_criterio_registrados():
    a = avaliar(res(valor="1", unidade=UG_L), crit(id_criterio=9, valor_max=D(1), id_unidade=C), UNID)
    assert (a.id_criterio, a.motivo) == (9, "Unidade do ensaio diferente da unidade da legislação")


def test_limite_aplicado_serializavel_sem_float():
    c = crit(valor_max=D("0.10"), max_estrito=True, vigencia_inicio=date(2026, 1, 1))
    limite = limite_aplicado(c)
    assert json.loads(json.dumps(limite)) == limite
    assert (limite["valor_max"], limite["max_estrito"], limite["vigencia_inicio"]) == ("0.10", True, "2026-01-01")
    assert not any(isinstance(v, float) for v in limite.values())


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
    # vigência inclusiva nas duas pontas
    assert escolher_criterio(todos, id_matriz=None, data_coleta=date(2025, 12, 31), **kw).id_criterio == 1
    assert escolher_criterio(todos, id_matriz=None, data_coleta=date(2026, 1, 1), **kw).id_criterio == 2


KW = dict(id_legislacao=1, id_classe=None, id_ensaio=1, data_coleta=date(2026, 6, 1))


def test_especificidade_matriz_e_origem_vence_matriz_que_vence_origem():
    geral = crit(id_criterio=1)
    so_origem = crit(id_criterio=2, id_origem=5)
    so_matriz = crit(id_criterio=3, id_matriz=7)
    ambos = crit(id_criterio=4, id_matriz=7, id_origem=5)
    assert escolher_criterio([geral, so_origem, so_matriz, ambos], id_matriz=7, id_origem=5, **KW).id_criterio == 4
    assert escolher_criterio([geral, so_origem, so_matriz], id_matriz=7, id_origem=5, **KW).id_criterio == 3
    assert escolher_criterio([geral, so_origem], id_matriz=7, id_origem=5, **KW).id_criterio == 2
    assert escolher_criterio([geral, so_origem, so_matriz], id_matriz=8, id_origem=6, **KW).id_criterio == 1


@pytest.mark.parametrize(
    ("criterio", "filtro"),
    [
        (crit(ativo=False), {}),
        (crit(id_legislacao=2), {}),
        (crit(id_ensaio=2), {}),
        (crit(id_classe=3), {}),  # legislação "Sem classe" não usa critério de classe
        (crit(), {"id_classe": 3}),  # critério sem classe não vale para a classe 3
        (crit(id_matriz=7), {"id_matriz": 8}),
        (crit(id_origem=5), {"id_origem": 6}),
    ],
)
def test_criterio_que_nao_se_aplica(criterio, filtro):
    args = dict(KW, id_matriz=None, id_origem=None) | filtro
    assert escolher_criterio([criterio], **args) is None
