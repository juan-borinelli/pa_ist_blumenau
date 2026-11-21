"""A3 + A2 · categoria pelo cadastro, interpretação dos valores e pendências (docs/04-pipeline.md)."""

from decimal import Decimal

from pipeline.classificacao import classificar
from pipeline.esquema import validar
from pipeline.layouts import adaptar
from tests.fixtures.planilhas import linhas_amostra_resultado, linhas_expedicao

D = Decimal
# espelha seed.sql: só os não analíticos têm categoria especial
CATEGORIAS = {
    "8437": "metadado_campo",
    "8438": "metadado_campo",
    "16307": "controle_qualidade",
    "11455": "administrativo",
}
ANALITICOS = ["91", "326", "334", "92", "132", "112", "784", "4329", "145", "15970", "794", "793", "3586"]
ANALITICOS_EXP = ["16", "6178", "793", "782", "48"]


def _classificar(linhas, categorias):
    return classificar(validar(adaptar(linhas)[1])[0], categorias)


def test_os_16_formatos_na_planilha_larga():
    df, pendencias = _classificar(linhas_amostra_resultado(), CATEGORIAS | dict.fromkeys(ANALITICOS, "analitico"))
    assert df["status"].value_counts().to_dict() == {"valido": 17, "sem_resultado": 1, "nao_analitico": 1}
    a1 = df[df["codigo_amostra"] == "90001/2026"].set_index("codigo_ensaio")
    assert (a1.loc["326", "operador"], a1.loc["326", "valor_numerico"]) == ("<", D("0.50"))
    assert a1.loc["334", "valor_texto"] == "Sim"
    assert a1.loc["3586", "valor_numerico"] == D("-27.7")
    assert a1.loc["794", "resultado_original"] == "4.61"  # guardado como texto, exatamente como veio
    assert [(p.tipo, p.codigo_amostra, p.codigo_ensaio, p.bloqueante) for p in pendencias] == [
        ("sem_resultado", "90002/2026", "4329", False)
    ]


def test_controle_de_qualidade_e_ignorado_pela_categoria_do_cadastro():
    df, _ = _classificar(linhas_amostra_resultado(), CATEGORIAS | dict.fromkeys(ANALITICOS, "analitico"))
    qc = df[df["codigo_ensaio"] == "16307"].iloc[0]
    assert (qc["categoria"], qc["status"], qc["operador"]) == ("controle_qualidade", "nao_analitico", None)


def test_foto_e_coordenada_nao_passam_pelo_interpretador():
    df, pendencias = _classificar(linhas_expedicao(), CATEGORIAS | dict.fromkeys(ANALITICOS_EXP, "analitico"))
    assert not pendencias  # 'S' e 'lat,long' não viram valor_nao_reconhecido
    foto = df[df["codigo_ensaio"] == "8437"]
    assert set(foto["status"]) == {"nao_analitico"}
    coord = df[df["codigo_ensaio"] == "8438"].iloc[0]
    assert (coord["resultado_original"], coord["coordenada"]) == ("(coordenada)", "-26.900000,-49.070000")  # LGPD
    assert (coord["status"], coord["latitude"], coord["longitude"]) == (
        "nao_analitico",
        D("-26.900000"),
        D("-49.070000"),
    )


def test_ensaio_desconhecido_uma_pendencia_por_codigo_e_valor_ainda_interpretado():
    df, pendencias = _classificar(linhas_expedicao(), CATEGORIAS | {"6178": "analitico", "793": "analitico"})
    desconhecidos = [p for p in pendencias if p.tipo == "ensaio_desconhecido"]
    assert sorted(p.codigo_ensaio for p in desconhecidos) == ["16", "48", "782"]  # 16 aparece em 2 amostras
    assert all(p.bloqueante and p.nivel_resolucao == 2 for p in desconhecidos)
    assert "Cor Aparente" in next(p.mensagem for p in desconhecidos if p.codigo_ensaio == "16")
    cor = df[df["codigo_ensaio"] == "16"]
    assert set(cor["ensaio_conhecido"]) == {False}
    assert set(cor["status"]) == {"valido"}


def test_valor_nao_reconhecido_vira_pendencia_bloqueante():
    linhas = linhas_expedicao()
    linhas[1][7] = "4,6.1"
    df, pendencias = _classificar(linhas, CATEGORIAS | dict.fromkeys(ANALITICOS_EXP, "analitico"))
    assert [(p.tipo, p.codigo_amostra, p.codigo_ensaio, p.valor_original, p.bloqueante) for p in pendencias] == [
        ("valor_nao_reconhecido", "70001", "16", "4,6.1", True)
    ]
    assert df.loc[(df["codigo_amostra"] == "70001") & (df["codigo_ensaio"] == "16"), "status"].item() == (
        "nao_reconhecido"
    )


def test_resultado_vazio_na_expedicao_e_sem_resultado():
    linhas = linhas_expedicao()
    linhas[1][7] = None
    df, pendencias = _classificar(linhas, CATEGORIAS | dict.fromkeys(ANALITICOS_EXP, "analitico"))
    assert [(p.tipo, p.codigo_ensaio) for p in pendencias] == [("sem_resultado", "16")]
    linha = df[(df["codigo_amostra"] == "70001") & (df["codigo_ensaio"] == "16")].iloc[0]
    assert (linha["status"], linha["resultado_original"]) == ("sem_resultado", "")
