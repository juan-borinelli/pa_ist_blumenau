"""Conferência LOCAL com as exportações reais do IST em input/ (que nunca entra no git).

Pulado no CI e em qualquer máquina sem os arquivos. Não imprime nem compara dados: só contagens da spec.
"""

from pathlib import Path

import pytest

from pipeline.importacao import CatalogoImportacao, preparar_importacao

INPUT = Path(__file__).parent.parent / "input"
LARGA = INPUT / "tela_amostra_resultado.xlsx"
EXPEDICAO = INPUT / "Tela_Expedição.xlsx"
NAO_ANALITICOS = {"8437": "metadado_campo", "8438": "metadado_campo", "16307": "controle_qualidade"}


@pytest.mark.skipif(not LARGA.exists(), reason="planilha real ausente (normal no CI)")
def test_amostra_resultado_real_bate_com_a_spec():
    p = preparar_importacao(LARGA.read_bytes(), LARGA.name, CatalogoImportacao(categorias=NAO_ANALITICOS))
    # docs/04-pipeline.md: 4.944 resultados = 4.892 válidos + 51 sem resultado + 1 controle de qualidade
    assert p.contagem_status == {"valido": 4892, "sem_resultado": 51, "nao_analitico": 1}
    assert len(p.amostras) == 673
    assert not p.recusadas
    assert [a.mensagem for a in p.avisos if "Ano do código" not in a.mensagem] == []


@pytest.mark.skipif(not EXPEDICAO.exists(), reason="planilha real ausente (normal no CI)")
def test_expedicao_real_bate_com_a_spec():
    p = preparar_importacao(EXPEDICAO.read_bytes(), EXPEDICAO.name, CatalogoImportacao(categorias=NAO_ANALITICOS))
    assert len(p.resultados) == 15 and len(p.amostras) == 6
    assert not p.recusadas
    assert all(a.mensagem.startswith("Unidade") for a in p.avisos)  # catálogo vazio de unidades
    assert not [x for x in p.pendencias if x.tipo == "valor_nao_reconhecido"]
    coordenadas = p.resultados[p.resultados["codigo_ensaio"] == "8438"]
    assert coordenadas["latitude"].notna().all()
