"""A1 · validação de esquema (docs/04-pipeline.md, "Validação de esquema")."""

from datetime import datetime

import pytest

from pipeline.esquema import FUSO, converter_data, validar
from pipeline.layouts import adaptar
from tests.fixtures.planilhas import linhas_amostra_resultado, linhas_expedicao


def _canonico(linhas):
    return adaptar(linhas)[1]


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [
        ("02/03/2026 09:15:00", datetime(2026, 3, 2, 9, 15, tzinfo=FUSO)),
        ("02/03/2026 09:15", datetime(2026, 3, 2, 9, 15, tzinfo=FUSO)),
        ("05/03/2026", datetime(2026, 3, 5, tzinfo=FUSO)),
        (" 05/03/2026 ", datetime(2026, 3, 5, tzinfo=FUSO)),
        (datetime(2026, 3, 5, 8), datetime(2026, 3, 5, 8, tzinfo=FUSO)),  # célula de data do Excel
        (None, None),
        ("", None),
    ],
)
def test_converter_data(valor, esperado):
    assert converter_data(valor) == esperado


@pytest.mark.parametrize("valor", ["2026-03-05", "31/02/2026", "05/03/26", "ontem"])
def test_converter_data_recusa(valor):
    with pytest.raises(ValueError):
        converter_data(valor)


def test_planilha_sintetica_passa_limpa():
    df, pendencias, recusadas, avisos = validar(_canonico(linhas_amostra_resultado()))
    assert (len(df), pendencias, recusadas, avisos) == (19, [], [], [])
    assert df["data_coleta"].iloc[0] == datetime(2026, 3, 2, 9, 15, tzinfo=FUSO)


def test_expedicao_passa_limpa():
    df, pendencias, recusadas, avisos = validar(_canonico(linhas_expedicao()))
    assert (len(df), pendencias, recusadas, avisos) == (9, [], [], [])
    assert df["data_inicio_ensaio"].iloc[0] == datetime(2026, 3, 5, tzinfo=FUSO)


@pytest.mark.parametrize("codigo", ["ABC/2026", "90001/26", "90001-2026", " ", None])
def test_codigo_de_amostra_invalido_recusa_a_linha(codigo):
    linhas = linhas_amostra_resultado()
    linhas[1][0] = codigo
    df, _, recusadas, _ = validar(_canonico(linhas))
    assert len(recusadas) == 1  # uma linha da planilha, mesmo com vários ensaios
    assert recusadas[0].linha_planilha == 2
    assert "Código de amostra inválido" in recusadas[0].motivo
    assert "90001/2026" not in set(df["codigo_amostra"])
    assert len(df) == 10


def test_codigo_sem_ano_e_aceito():
    linhas = linhas_expedicao()
    df, _, recusadas, _ = validar(_canonico(linhas))
    assert not recusadas and "70001" in set(df["codigo_amostra"])


def test_amostra_repetida_com_cabecalho_diferente_e_recusada():
    linhas = linhas_amostra_resultado()
    repetida = list(linhas[1])
    repetida[2] = "09/03/2026 09:15:00"  # outra data de coleta
    linhas.append(repetida)
    df, _, recusadas, _ = validar(_canonico(linhas))
    assert {r.linha_planilha for r in recusadas} == {2, 5}
    assert all("cabeçalho diferentes" in r.motivo for r in recusadas)
    assert "90001/2026" not in set(df["codigo_amostra"])


def test_ensaio_repetido_na_amostra_e_recusado():
    linhas = linhas_expedicao()
    linhas.append(list(linhas[1]))  # Cor Aparente da 70001 duas vezes
    df, _, recusadas, _ = validar(_canonico(linhas))
    assert [r.linha_planilha for r in recusadas] == [2, 11]
    assert len(df) == 8


def test_datas_invalidas_viram_aviso_uma_vez_por_amostra():
    linhas = linhas_amostra_resultado()
    linhas[1][2] = "32/03/2026 09:15:00"
    df, pendencias, recusadas, avisos = validar(_canonico(linhas))
    assert not pendencias and not recusadas
    assert [(a.codigo_amostra, a.mensagem) for a in avisos] == [
        ("90001/2026", "Data inválida em data coleta: '32/03/2026 09:15:00'")
    ]
    assert df.loc[df["codigo_amostra"] == "90001/2026", "data_coleta"].isna().all()


def test_conclusao_antes_da_coleta_e_ano_diferente_viram_aviso():
    linhas = linhas_amostra_resultado()
    linhas[1][3] = "01/03/2026 10:00:00"  # antes da coleta (02/03)
    linhas[2][0], linhas[2][2] = "90002/2025", "03/03/2026 08:00:00"
    _, _, _, avisos = validar(_canonico(linhas))
    assert [(a.codigo_amostra, a.mensagem) for a in avisos] == [
        ("90001/2026", "Data de conclusão anterior à data de coleta"),
        ("90002/2025", "Ano do código diferente do ano da coleta (2026)"),
    ]


def test_amostra_ja_aprovada_gera_pendencia_bloqueante_de_nivel_3_e_sai_do_lote():
    df, pendencias, recusadas, _ = validar(_canonico(linhas_amostra_resultado()), amostras_aprovadas={"90002/2026"})
    assert [(p.tipo, p.codigo_amostra, p.bloqueante, p.nivel_resolucao) for p in pendencias] == [
        ("amostra_ja_aprovada", "90002/2026", True, 3)
    ]
    assert "90002/2026" not in set(df["codigo_amostra"]) and not recusadas


def test_amostra_em_andamento_e_recusada_com_motivo():
    em_andamento = {"90001/2026": "já está em conferência"}
    df, pendencias, recusadas, _ = validar(_canonico(linhas_amostra_resultado()), amostras_em_andamento=em_andamento)
    assert [(r.linha_planilha, r.motivo) for r in recusadas] == [(2, "Amostra 90001/2026 já está em conferência")]
    assert "90001/2026" not in set(df["codigo_amostra"]) and not pendencias
