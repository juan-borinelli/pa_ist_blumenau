"""UC12 · critério a partir do VMP, unidade, vigência e limite conflitante (SES 1468)."""

from datetime import date
from decimal import Decimal

import pytest

from pipeline.regulatorio import (
    NovoCriterio,
    descricao_limite_banco,
    fim_da_versao_anterior,
    limites_conflitantes,
)
from pipeline.unidades import CatalogoUnidades, chave_unidade

D = Decimal
MG_L, UG_L = 1, 2
UNIDADES = CatalogoUnidades(apelidos={chave_unidade("mg/L"): MG_L, chave_unidade("µg/L"): UG_L, "ug/l": UG_L})


def novo(**kw):
    base = dict(
        id_legislacao=1,
        id_classe=None,
        id_ensaio=10,
        id_matriz=None,
        id_origem=None,
        id_unidade=MG_L,
        texto_vmp="até 15,00",
        vigencia_inicio=date(2022, 1, 1),
    )
    return NovoCriterio(**(base | kw))


def test_vmp_interpretado_vira_colunas_do_banco_sem_float():
    c = novo(texto_vmp="de 6,00 a 9,00 mg/L", alarme_max="8,5")
    assert c.erros(UNIDADES) == []
    assert c.descricao() == "faixa 6,00 ≤ v ≤ 9,00"
    dados = c.para_banco()
    assert (dados["tipo_limite"], dados["valor_min_permitido"], dados["valor_max_permitido"]) == (
        "faixa",
        "6.00",
        "9.00",
    )
    assert (dados["valor_max_alarme"], dados["vigencia_inicio"], dados["texto_vmp"]) == (
        "8.5",
        "2022-01-01",
        "de 6,00 a 9,00 mg/L",
    )
    assert not any(isinstance(v, float) for v in dados.values())


@pytest.mark.parametrize(
    ("texto", "colunas"),
    [
        ("inferior a 40", ("maximo", None, False, "40", True)),
        ("superior a 5", ("minimo", "5", True, None, False)),
        ("Ausente", ("qualitativo", None, False, None, False)),
        ("Até 120,0mg/L ou remoção de 60%", ("composto", None, False, None, False)),
    ],
)
def test_tipos_de_limite(texto, colunas):
    d = novo(texto_vmp=texto).para_banco()
    assert (
        d["tipo_limite"],
        d["valor_min_permitido"],
        d["min_estrito"],
        d["valor_max_permitido"],
        d["max_estrito"],
    ) == (colunas)


@pytest.mark.parametrize(
    ("kw", "erro"),
    [
        ({"texto_vmp": "N.A"}, "não tem limite"),
        ({"texto_vmp": "PA"}, "'PA'"),
        ({"texto_vmp": "qualquer coisa"}, "não reconhecido"),
        ({"texto_vmp": "até 0,10 µg/L"}, "unidade escrita no VMP (µg/L)"),
        ({"texto_vmp": "até 0,10 kg/L"}, "unidade escrita no VMP (kg/L)"),
        ({"vigencia_fim": date(2021, 12, 31)}, "fim da vigência"),
        ({"alarme_min": "1.2.3"}, "Alarme"),
    ],
)
def test_criterio_com_erro(kw, erro):
    assert any(erro in e for e in novo(**kw).erros(UNIDADES))


def test_unidade_do_vmp_por_apelido_e_aceita():
    assert novo(texto_vmp="até 0,10 ug/L", id_unidade=UG_L).erros(UNIDADES) == []


def existente(**kw):
    base = dict(
        id_criterio=99,
        id_legislacao=1,
        id_classe=None,
        id_ensaio=11,  # outro código, mesmo analito
        id_matriz=None,
        id_origem=None,
        id_unidade=MG_L,
        tipo_limite="maximo",
        valor_min_permitido=None,
        min_estrito=False,
        valor_max_permitido=15,
        max_estrito=False,
        valor_qualitativo=None,
        vigencia_inicio="2020-01-01",
        vigencia_fim=None,
        ativo=True,
    )
    return base | kw


ANALITOS = {10: "propanil", 11: "propanil", 12: "glifosato"}


def test_mesmo_limite_no_mesmo_analito_nao_e_conflito():
    assert limites_conflitantes(novo(), [existente()], ANALITOS) == []
    assert limites_conflitantes(novo(), [existente(valor_max_permitido="15.00")], ANALITOS) == []  # 15 == 15,00


@pytest.mark.parametrize(
    ("kw", "conflita"),
    [
        ({"valor_max_permitido": 20}, True),
        ({"max_estrito": True}, True),  # < 15 é diferente de ≤ 15
        ({"id_unidade": UG_L}, True),
        ({"valor_max_permitido": 20, "id_ensaio": 12}, False),  # outro analito
        ({"valor_max_permitido": 20, "id_classe": 3}, False),  # outra classe
        ({"valor_max_permitido": 20, "id_matriz": 7}, False),
        ({"valor_max_permitido": 20, "id_legislacao": 2}, False),
        ({"valor_max_permitido": 20, "ativo": False}, False),
        ({"valor_max_permitido": 20, "vigencia_fim": "2021-12-31"}, False),  # vigências não se sobrepõem
        ({"valor_max_permitido": 20, "id_ensaio": 10}, False),  # o mesmo ensaio é versão, não conflito
    ],
)
def test_limite_conflitante(kw, conflita):
    assert bool(limites_conflitantes(novo(), [existente(**kw)], ANALITOS)) is conflita


def test_ensaio_sem_analito_nao_compara():
    assert limites_conflitantes(novo(), [existente(valor_max_permitido=20)], {10: None, 11: None}) == []


def test_versao_anterior_termina_na_vespera():
    assert fim_da_versao_anterior(date(2026, 1, 1)) == date(2025, 12, 31)


@pytest.mark.parametrize(
    ("kw", "texto"),
    [
        ({}, "máximo v ≤ 15"),
        ({"valor_max_permitido": "0.10", "max_estrito": True}, "máximo v < 0,10"),
        (
            {"tipo_limite": "faixa", "valor_min_permitido": "6.00", "valor_max_permitido": "9.00"},
            "faixa 6,00 ≤ v ≤ 9,00",
        ),
        ({"tipo_limite": "minimo", "valor_min_permitido": 5, "valor_max_permitido": None}, "mínimo v ≥ 5"),
        ({"tipo_limite": "qualitativo", "valor_qualitativo": "Ausente"}, "qualitativo = Ausente"),
    ],
)
def test_descricao_limite_banco(kw, texto):
    assert descricao_limite_banco(existente(**kw)) == texto
