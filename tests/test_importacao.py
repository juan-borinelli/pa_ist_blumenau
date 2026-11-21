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
    assert not p.recusadas and not p.avisos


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
