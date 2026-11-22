"""UC02 · da planilha à prévia, de ponta a ponta (sem banco)."""

import pytest

from pipeline import __version__
from pipeline.arquivo import ArquivoInvalido, hash_sha256
from pipeline.importacao import CatalogoImportacao, preparar_importacao
from pipeline.layouts import LayoutInvalido
from pipeline.vinculo import normalizar_texto_ponto, sugerir_ponto
from tests.fixtures.planilhas import amostra_resultado_xlsx, expedicao_xlsx, planilha_xlsx

CATALOGO = CatalogoImportacao(
    categorias={"8437": "metadado_campo", "8438": "metadado_campo", "16307": "controle_qualidade"}
    | dict.fromkeys(["16", "6178", "793", "782", "48"], "analitico"),
    aliases_ponto={"ponto ficticio a (saida)": 7},
)


def test_previa_da_expedicao():
    conteudo = expedicao_xlsx()
    p = preparar_importacao(conteudo, "expedicao.xlsx", CATALOGO)
    assert (p.layout, p.hash_sha256, p.versao_pipeline) == ("expedicao", hash_sha256(conteudo), __version__)
    assert p.contagem_status == {"valido": 6, "nao_analitico": 3}
    assert p.amostras[["codigo_amostra", "id_ponto_sugerido"]].values.tolist() == [["70001", 7], ["70002", None]]
    # sugestão não é vínculo: as duas amostras continuam sem ponto
    assert [(x.tipo, x.codigo_amostra) for x in p.pendencias] == [
        ("amostra_sem_ponto", "70001"),
        ("amostra_sem_ponto", "70002"),
    ]
    assert p.bloqueantes == 2
    assert not p.recusadas
    assert all(a.mensagem.startswith("Unidade") for a in p.avisos)  # catálogo de teste sem unidades


def test_previa_da_planilha_larga_com_ensaios_desconhecidos():
    p = preparar_importacao(amostra_resultado_xlsx(), "amostra_resultado.xlsx", CATALOGO)
    assert p.layout == "amostra_resultado"
    assert len(p.amostras) == 3 and len(p.resultados) == 19
    tipos = [x.tipo for x in p.pendencias]
    assert tipos.count("amostra_sem_ponto") == 3
    assert tipos.count("ensaio_desconhecido") == 12  # dos 13 analíticos, o catálogo de teste só conhece o 793
    assert tipos.count("sem_resultado") == 1


def test_nada_e_descartado_em_silencio():
    """Toda célula preenchida vira resultado ou linha recusada."""
    p = preparar_importacao(amostra_resultado_xlsx(), "a.xlsx", CATALOGO)
    assert len(p.resultados) + len(p.recusadas) == 19


@pytest.mark.parametrize(
    ("conteudo", "nome", "erro"),
    [
        (b"nao e planilha", "a.xlsx", ArquivoInvalido),
        (planilha_xlsx([["Nome", "Idade"], ["x", 1]]), "a.xlsx", LayoutInvalido),
    ],
)
def test_arquivo_ou_layout_invalido(conteudo, nome, erro):
    with pytest.raises(erro):
        preparar_importacao(conteudo, nome, CATALOGO)


@pytest.mark.parametrize(
    ("texto", "chave"),
    [
        ("Ponto Fictício A (Saída)", "ponto ficticio a (saida)"),
        ("  PONTO   fictício a (saída) ", "ponto ficticio a (saida)"),
        ("", None),
        (None, None),
        ("x" * 300, "x" * 200),
    ],
)
def test_normalizar_texto_ponto(texto, chave):
    assert normalizar_texto_ponto(texto) == chave


def test_sugerir_ponto():
    aliases = {"poco exemplo b": 3}
    assert sugerir_ponto("Poço Exemplo B", aliases) == 3
    assert sugerir_ponto("Poço Exemplo C", aliases) is None
    assert sugerir_ponto(None, aliases) is None


def _catalogo_com_unidades():
    from pipeline.unidades import CatalogoUnidades, chave_unidade

    apelidos = {"Pt/Co": 1, "µg/L": 2, "-": 3, "NTU": 4}
    return CatalogoImportacao(
        categorias=CATALOGO.categorias,
        unidades=CatalogoUnidades(apelidos={chave_unidade(a): i for a, i in apelidos.items()}),
    )


def test_unidade_resolvida_pelo_apelido_e_aviso_para_desconhecida():
    p = preparar_importacao(expedicao_xlsx(), "e.xlsx", _catalogo_com_unidades())
    por_ensaio = dict(zip(p.resultados["codigo_ensaio"], p.resultados["id_unidade"], strict=False))
    assert (por_ensaio["16"], por_ensaio["6178"], por_ensaio["793"], por_ensaio["8437"]) == (1, 2, 3, None)
    assert [a.mensagem for a in p.avisos] == [
        "Unidade 'µS' não cadastrada: o resultado fica sem unidade até o cadastro (UC10)"
    ]


def test_payload_para_gravar_lote():
    import json

    from pipeline.importacao import montar_payload

    p = preparar_importacao(amostra_resultado_xlsx(), "a.xlsx", CATALOGO)
    corpo = montar_payload(p)
    texto = json.dumps(corpo)  # serializável sem conversor
    assert json.loads(texto) == corpo
    assert (len(corpo["amostras"]), len(corpo["resultados"]), len(corpo["pendencias"])) == (3, 19, 16)
    assert {e["codigo_ensaio"] for e in corpo["ensaios_novos"]} == {
        "91", "326", "334", "92", "132", "112", "784", "4329", "145", "15970", "794", "3586",
    }  # fmt: skip
    a1 = corpo["amostras"][0]
    assert (a1["codigo_interno"], a1["data_coleta"]) == ("90001/2026", "2026-03-02T09:15:00-03:00")
    r = next(x for x in corpo["resultados"] if x["codigo_ensaio"] == "132" and x["codigo_amostra"] == "90002/2026")
    assert (r["operador"], r["valor_numerico"], r["resultado_original"]) == ("=", "3360000000", " 3.360.000.000")
    assert not any(isinstance(v, float) for x in corpo["resultados"] for v in x.values())


def test_aprovada_vira_pendencia_e_em_andamento_e_recusada_na_previa():
    catalogo = CatalogoImportacao(
        categorias=CATALOGO.categorias,
        amostras_aprovadas={"70001"},
        amostras_em_andamento={"70002": "está no lote 9, aguardando liberação"},
    )
    p = preparar_importacao(expedicao_xlsx(), "e.xlsx", catalogo)
    assert p.resultados.empty and p.amostras.empty
    assert [x.tipo for x in p.pendencias] == ["amostra_ja_aprovada"]
    assert {r.motivo for r in p.recusadas} == {"Amostra 70002 está no lote 9, aguardando liberação"}


def test_catalogo_pode_ser_funcao_dos_codigos_do_arquivo():
    pedidos = []

    def carregar(codigos):
        pedidos.append(codigos)
        return CATALOGO

    preparar_importacao(expedicao_xlsx(), "e.xlsx", carregar)
    assert pedidos == [["70001", "70002"]]


def test_coordenada_vai_para_a_amostra_e_nao_para_o_resultado():
    from pipeline.importacao import montar_payload

    corpo = montar_payload(preparar_importacao(expedicao_xlsx(), "e.xlsx", CATALOGO))
    amostras = {a["codigo_interno"]: a["coordenada_coleta"] for a in corpo["amostras"]}
    assert amostras == {"70001": "-26.900000,-49.070000", "70002": None}
    assert "-26.900000,-49.070000" not in str(corpo["resultados"]) + str(corpo["pendencias"])
    coord = next(r for r in corpo["resultados"] if r["codigo_ensaio"] == "8438")
    assert (coord["resultado_original"], coord["status"]) == ("(coordenada)", "nao_analitico")


def test_planilha_de_historico():
    from tests.fixtures.planilhas import historico_xlsx

    p = preparar_importacao(historico_xlsx(), "h.xlsx", CatalogoImportacao(categorias={"48": "analitico"}))
    assert len(p.amostras) == 6 and p.contagem_status == {"valido": 6}
    assert not p.recusadas and not p.avisos
