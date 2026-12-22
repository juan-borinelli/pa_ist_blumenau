"""A7 · alerta de desvio, A8 · correlação e UC08 · tendência."""

from datetime import date, timedelta
from decimal import Decimal

import pytest

from pipeline.correlacao import Regra, ResultadoCorrelacao, checar
from pipeline.historico import ParametrosDesvio, PontoHistorico, alerta_desvio, faixa_de_alerta, tendencia

D = Decimal
MG, UG = 1, 2
P = ParametrosDesvio()


def hist(*valores, op="=", unidade=MG):
    return [PontoHistorico(date(2026, 1, 1) + timedelta(days=i), op, D(v), unidade) for i, v in enumerate(valores)]


def test_faixa_de_alerta_media_mais_k_dp():
    media, dp, limite = faixa_de_alerta([D(10), D(12), D(14)], D("1.2"))
    assert (media, dp, limite) == (D(12), D(2), D("14.4"))


@pytest.mark.parametrize(
    ("valor", "alerta"),
    [("14.4", False), ("14.5", True), ("9", False)],  # limite 14,4: igual não alerta; queda não alerta
)
def test_alerta_acima_de_media_mais_k_dp(valor, alerta):
    a = alerta_desvio("=", D(valor), MG, hist(10, 12, 14), P)
    assert (a is not None) is alerta
    if a:
        assert (a.n_historico, a.media, a.limite_alerta, a.valor) == (3, D(12), D("14.4"), D(valor))
        assert "1.2" in a.regra


def test_minimo_de_historico():
    assert alerta_desvio("=", D(100), MG, hist(10, 12), P) is None  # só 2 (mínimo 3)


def test_so_resultados_iguais_e_mesma_unidade_entram():
    historico = hist(10, 12, 14) + hist(1, 1, 1, op="<") + hist(9000, 9000, 9000, unidade=UG)
    a = alerta_desvio("=", D(15), MG, historico, P)
    assert a is not None and a.n_historico == 3 and a.media == D(12)


def test_so_os_mais_recentes():
    # mais novo primeiro (ordem do banco): os 6 primeiros valem
    historico = hist(10, 10, 10, 10, 10, 11, 500, 500)
    a = alerta_desvio("=", D(12), MG, historico, P)
    assert a is not None and a.n_historico == 6


@pytest.mark.parametrize(("op", "valor"), [("<", "100"), (">", "100"), ("=", None)])
def test_resultado_sem_valor_exato_nao_alerta(op, valor):
    assert alerta_desvio(op, None if valor is None else D(valor), MG, hist(10, 12, 14), P) is None


def test_desvio_zero_alerta_qualquer_aumento():
    assert alerta_desvio("=", D("10.1"), MG, hist(10, 10, 10), P) is not None
    assert alerta_desvio("=", D(10), MG, hist(10, 10, 10), P) is None


# ---------------- A8 ----------------
REGRAS = [
    Regra("DBO", "DQO", "DBO não pode ser maior que DQO"),
    Regra("Ferro dissolvido", "Ferro total", "dissolvido ≤ total"),
]


def r(analito, op, valor, unidade=MG, nome=None):
    return ResultadoCorrelacao(analito, nome or analito, op, None if valor is None else D(valor), unidade)


@pytest.mark.parametrize(
    ("dbo", "dqo", "viola"),
    [
        (("=", "5"), ("=", "10"), False),
        (("=", "10"), ("=", "10"), False),  # igual pode
        (("=", "11"), ("=", "10"), True),
        (("<", "50"), ("=", "10"), False),  # DBO <50 pode ser 1
        (("=", "5"), ("<", "2"), True),  # DQO < 2, DBO = 5: certo
        (("=", "2"), ("<", "2"), True),  # DQO < 2 e DBO = 2
        (("=", "1"), ("<", "2"), False),
        ((">", "10"), ("=", "10"), True),
        ((">", "5"), ("=", "10"), False),
        (("=", "11"), (">", "10"), False),  # DQO > 10 pode ser 1000
    ],
)
def test_correlacao_respeita_operadores(dbo, dqo, viola):
    avisos = checar([r("dbo", *dbo, nome="DBO"), r("dqo", *dqo, nome="DQO")], REGRAS)
    assert bool(avisos) is viola


def test_correlacao_normaliza_o_analito_da_regra_e_exige_mesma_unidade():
    avisos = checar([r("ferro dissolvido", "=", "2.5"), r("ferro total", "=", "1")], REGRAS)
    assert avisos == ["ferro dissolvido (= 2,5) maior que ferro total (= 1): dissolvido ≤ total"]
    assert checar([r("ferro dissolvido", "=", "2000", UG), r("ferro total", "=", "1", MG)], REGRAS) == []


def test_correlacao_sem_par_nao_avisa():
    assert checar([r("dbo", "=", "500")], REGRAS) == []
    assert checar([r(None, "=", "1")], REGRAS) == []


# ---------------- tendência (UC08) ----------------
HOJE = date(2026, 11, 22)


def serie(*valores, passo=30):
    return [(HOJE - timedelta(days=passo * (len(valores) - 1 - i)), D(v)) for i, v in enumerate(valores)]


def test_tendencia_crescente_cruza_o_limite_em_breve():
    t = tendencia(serie(10, 11, 12, 13, 14), D(15), HOJE)  # +1 a cada 30 dias, chega a 15 em ~30 dias
    assert t is not None and t.alerta
    assert t.cruza_limite_em == HOJE + timedelta(days=30)
    assert t.inclinacao_por_dia == D(1) / D(30)


def test_tendencia_longe_do_limite_nao_alerta():
    t = tendencia(serie(10, 11, 12, 13, 14), D(100), HOJE)
    assert t is not None and not t.alerta and t.cruza_limite_em > HOJE + timedelta(days=90)


def test_tendencia_decrescente_ou_sem_limite():
    assert tendencia(serie(14, 13, 12, 11, 10), D(15), HOJE).cruza_limite_em is None
    assert tendencia(serie(10, 11, 12, 13, 14), None, HOJE).alerta is False


def test_tendencia_exige_5_medicoes_em_dias_diferentes():
    assert tendencia(serie(10, 11, 12, 13), D(15), HOJE) is None
    assert tendencia([(HOJE, D(v)) for v in (1, 2, 3, 4, 5)], D(15), HOJE) is None


def test_pontos_para_grafico_so_iguais_em_ordem_de_coleta():
    from pipeline.historico import pontos_do_grafico, serie_para_estatistica

    h = [
        PontoHistorico(date(2026, 3, 1), "=", D(3), MG),
        PontoHistorico(date(2026, 1, 1), "<", D(1), MG),
        PontoHistorico(date(2026, 2, 1), "=", D(2), MG),
        PontoHistorico(date(2026, 4, 1), "=", D(9), MG, aprovada=False),
    ]
    assert pontos_do_grafico(h) == [
        (date(2026, 2, 1), D(2), True),
        (date(2026, 3, 1), D(3), True),
        (date(2026, 4, 1), D(9), False),  # aparece no gráfico, vazado
    ]
    assert serie_para_estatistica(h) == [(date(2026, 2, 1), D(2)), (date(2026, 3, 1), D(3))]


def test_amostra_nao_aprovada_nao_entra_na_estatistica():
    pendentes = [PontoHistorico(date(2026, 1, 1), "=", D(v), MG, aprovada=False) for v in (1, 1, 1)]
    assert alerta_desvio("=", D(500), MG, pendentes, P) is None  # sem 3 aprovadas, sem alerta
    aprovadas = hist(10, 12, 14)
    a = alerta_desvio("=", D(15), MG, pendentes + aprovadas, P)
    assert a is not None and a.n_historico == 3 and a.media == D(12)  # as pendentes não puxam a média


def test_maximo_conta_so_as_aprovadas():
    recentes_pendentes = [PontoHistorico(date(2026, 6, 1), "=", D(1), MG, aprovada=False) for _ in range(6)]
    a = alerta_desvio("=", D(15), MG, recentes_pendentes + hist(10, 12, 14), P)
    assert a is not None and a.n_historico == 3


def test_planilha_de_historico_alerta_so_em_junho():
    from tests.fixtures.planilhas import linhas_historico

    valores = [D(str(linha[4])) for linha in linhas_historico()[1:]]
    alertas = []
    for i, v in enumerate(valores):
        anteriores = [PontoHistorico(date(2026, j + 1, 10), "=", valores[j], MG) for j in reversed(range(i))]
        alertas.append(alerta_desvio("=", v, MG, anteriores, P) is not None)
    assert alertas == [False, False, False, False, False, True]


def test_tendencia_com_inclinacao_minuscula_nao_estoura_a_data():
    # auditoria de 04/12: dias até o limite ~1e21 dava OverflowError e derrubava a página Histórico
    from datetime import date, timedelta
    from decimal import Decimal

    from pipeline.historico import tendencia

    d0 = date(2026, 1, 1)
    pontos = [(d0 + timedelta(days=i), Decimal("1") + Decimal(i) * Decimal("1e-20")) for i in range(6)]
    t = tendencia(pontos, Decimal("10"), date(2026, 2, 1))
    assert t is not None and t.inclinacao_por_dia > 0
    assert t.cruza_limite_em is None and not t.alerta
