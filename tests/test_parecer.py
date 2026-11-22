"""A6 · textos do parecer sugerido (docs/04-pipeline.md, tabela "Parecer sugerido")."""

import pytest

from pipeline.parecer import TEXTO_ATENDE, TEXTO_SEM_CRITERIO, ItemParecer, gerar_parecer

C430, C299 = "CONAMA 430/2011", "CONSEMA nº 299"


def item(parametro, status, legislacao=C430):
    return ItemParecer(parametro, legislacao, status)


def test_tudo_atende():
    texto, conclusivo = gerar_parecer([item("pH", "atende"), item("DBO", "atende", C299)])
    assert (texto, conclusivo) == (TEXTO_ATENDE, "favoravel")


def test_sem_criterio_nao_entra_no_texto():
    texto, conclusivo = gerar_parecer([item("pH", "atende"), item("Cor", "sem_criterio")])
    assert (texto, conclusivo) == (TEXTO_ATENDE, "favoravel")


def test_excecao_em_uma_legislacao():
    texto, conclusivo = gerar_parecer([item("pH", "atende"), item("DBO", "nao_atende", C299)])
    assert texto == (
        "Os resultados atendem às especificações aplicadas neste documento, "
        "exceto para o parâmetro DBO (CONSEMA nº 299)."
    )
    assert conclusivo == "desfavoravel"


def test_excecoes_em_varias_legislacoes():
    texto, _ = gerar_parecer([item("DBO", "nao_atende", C299), item("Zinco total", "nao_atende", C430)])
    assert texto.endswith("exceto para os parâmetros DBO (CONSEMA nº 299) e Zinco total (CONAMA 430/2011).")


def test_varios_parametros_da_mesma_legislacao_e_sem_repetir():
    itens = [
        item("DBO", "nao_atende"),
        item("Zinco", "nao_atende"),
        item("Óleos", "nao_atende"),
        item("DBO", "nao_atende"),
    ]
    texto, _ = gerar_parecer(itens)
    assert texto.endswith("exceto para os parâmetros DBO, Zinco e Óleos (CONAMA 430/2011).")


def test_inconclusivo_e_nao_avaliavel_entram_na_frase_final():
    texto, conclusivo = gerar_parecer([item("pH", "atende"), item("Zinco", "inconclusivo")])
    assert texto == TEXTO_ATENDE + " O parâmetro Zinco (CONAMA 430/2011) não pôde ser avaliado automaticamente."
    assert conclusivo == "inconclusivo"
    texto, _ = gerar_parecer([item("Zinco", "inconclusivo"), item("THM", "nao_avaliavel", C299)])
    assert texto.endswith(
        "Os parâmetros Zinco (CONAMA 430/2011) e THM (CONSEMA nº 299) não puderam ser avaliados automaticamente."
    )


def test_nao_atende_vence_inconclusivo():
    texto, conclusivo = gerar_parecer([item("DBO", "nao_atende"), item("Zinco", "inconclusivo")])
    assert conclusivo == "desfavoravel"
    assert "exceto para o parâmetro DBO (CONAMA 430/2011)." in texto
    assert texto.endswith("O parâmetro Zinco (CONAMA 430/2011) não pôde ser avaliado automaticamente.")


@pytest.mark.parametrize("itens", [[], [item("Cor", "sem_criterio")]])
def test_nada_avaliado_e_inconclusivo(itens):
    assert gerar_parecer(itens) == (TEXTO_SEM_CRITERIO, "inconclusivo")
