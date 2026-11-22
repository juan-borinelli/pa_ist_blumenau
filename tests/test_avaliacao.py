"""A5 + A6 · relatório inteiro: resultados × legislações, data de referência e parecer."""

import json
from datetime import date
from decimal import Decimal

from pipeline import __version__
from pipeline.avaliacao import (
    AmostraParaAvaliar,
    LegislacaoAplicada,
    ResultadoParaAvaliar,
    avaliar_relatorio,
    data_de_referencia,
)
from pipeline.conformidade import Criterio
from pipeline.unidades import CatalogoUnidades

D = Decimal
MG_L, UG_L, ADIM = 1, 2, 3
PH, ZN, THM, FOTO = 10, 11, 12, 13
C430 = LegislacaoAplicada(1, None, "CONAMA 430/2011")
ESTADUAL = LegislacaoAplicada(2, 5, "CONSEMA nº 181")
UNID = CatalogoUnidades(conversoes={(UG_L, MG_L): D("0.001")})
HOJE = date(2026, 11, 22)


def crit(id_criterio, id_legislacao, id_ensaio, unidade, tipo="maximo", id_classe=None, **kw):
    return Criterio(id_criterio, id_legislacao, id_classe, id_ensaio, None, None, unidade, tipo, **kw)


CRITERIOS = [
    crit(1, 1, PH, ADIM, "faixa", valor_min=D(5), valor_max=D(9)),
    crit(2, 1, ZN, MG_L, valor_max=D("5.0"), vigencia_inicio=date(2011, 5, 16), vigencia_fim=date(2025, 12, 31)),
    crit(3, 1, ZN, MG_L, valor_max=D("2.0"), vigencia_inicio=date(2026, 1, 1)),  # nova versão
    crit(4, 1, THM, MG_L, valor_max=D("0.10")),
    crit(5, 2, ZN, MG_L, valor_max=D("1.0"), id_classe=5),
]


def res(id_resultado, id_ensaio, parametro, valor=None, unidade=MG_L, op="=", texto=None, status="valido", avalia=True):
    v = None if valor is None else D(valor)
    return ResultadoParaAvaliar(id_resultado, id_ensaio, parametro, op, v, texto, unidade, status, avalia)


RESULTADOS = [
    res(100, PH, "pH", "7.2", unidade=ADIM),
    res(101, ZN, "Zinco", "3.0"),
    res(102, THM, "Trihalometanos", "8.00", unidade=UG_L, op="<"),
    res(103, FOTO, "Registro fotográfico", status="nao_analitico", avalia=False),
]


def amostra(coleta=date(2025, 6, 1), conclusao=None):
    return AmostraParaAvaliar(coleta, conclusao, None, None)


def por_chave(r):
    return {(a["id_resultado"], a["id_legislacao"]): a for a in r.avaliacoes}


def test_um_veredito_por_resultado_e_legislacao():
    r = avaliar_relatorio(amostra(), [C430, ESTADUAL], RESULTADOS, CRITERIOS, UNID, HOJE)
    assert len(r.avaliacoes) == 6  # 3 resultados avaliáveis × 2 legislações; a foto fica de fora
    assert r.ignorados == 1
    a = por_chave(r)
    assert a[(100, 1)]["status"] == "atende"
    assert (a[(101, 1)]["status"], a[(101, 1)]["id_criterio"]) == ("atende", 2)  # 2025: limite antigo 5,0
    assert (a[(102, 1)]["status"], a[(102, 1)]["fator_conversao"]) == ("atende", "0.001")  # µg/L -> mg/L
    assert (a[(101, 2)]["status"], a[(101, 2)]["id_classe"]) == ("nao_atende", 5)
    assert (a[(100, 2)]["status"], a[(100, 2)]["id_criterio"], a[(100, 2)]["limite_aplicado"]) == (
        "sem_criterio",
        None,
        None,
    )


def test_vigencia_pela_data_da_coleta_nao_pela_de_hoje():
    r = avaliar_relatorio(amostra(coleta=date(2026, 3, 1)), [C430], RESULTADOS, CRITERIOS, UNID, HOJE)
    zn = por_chave(r)[(101, 1)]
    assert (zn["status"], zn["id_criterio"]) == ("nao_atende", 3)  # 3,0 > 2,0 da versão de 2026


def test_parecer_sugerido():
    r = avaliar_relatorio(amostra(), [C430, ESTADUAL], RESULTADOS, CRITERIOS, UNID, HOJE)
    assert r.parecer_conclusivo == "desfavoravel"
    assert r.parecer_sugerido == (
        "Os resultados atendem às especificações aplicadas neste documento, "
        "exceto para o parâmetro Zinco (CONSEMA nº 181)."
    )
    so_federal = avaliar_relatorio(amostra(), [C430], RESULTADOS, CRITERIOS, UNID, HOJE)
    assert so_federal.parecer_conclusivo == "favoravel"


def test_linhas_prontas_para_jsonb_e_com_versao():
    r = avaliar_relatorio(amostra(), [C430], RESULTADOS, CRITERIOS, UNID, HOJE)
    assert json.loads(json.dumps(r.avaliacoes)) == r.avaliacoes
    assert {a["versao_pipeline"] for a in r.avaliacoes} == {__version__}
    assert r.avaliacoes[0]["limite_aplicado"]["valor_max"] == "9"


def test_ensaio_nao_revisado_nao_e_avaliado():
    resultados = [res(101, ZN, "Zinco", "3.0", avalia=False)]
    r = avaliar_relatorio(amostra(), [C430], resultados, CRITERIOS, UNID, HOJE)
    assert (r.avaliacoes, r.ignorados, r.parecer_conclusivo) == ([], 1, "inconclusivo")


def test_sem_legislacao_nao_ha_avaliacao():
    r = avaliar_relatorio(amostra(), [], RESULTADOS, CRITERIOS, UNID, HOJE)
    assert r.avaliacoes == [] and r.parecer_conclusivo == "inconclusivo"


def test_data_de_referencia_e_motivo():
    assert data_de_referencia(amostra(), HOJE) == (date(2025, 6, 1), "")
    ref, aviso = data_de_referencia(amostra(coleta=None, conclusao=date(2025, 7, 1)), HOJE)
    assert ref == date(2025, 7, 1) and "conclusão" in aviso
    ref, aviso = data_de_referencia(amostra(coleta=None), HOJE)
    assert ref == HOJE and "hoje" in aviso
    r = avaliar_relatorio(amostra(coleta=None), [C430], RESULTADOS[:1], CRITERIOS, UNID, HOJE)
    assert r.avaliacoes[0]["motivo"].startswith("Vigência pela data de hoje")
