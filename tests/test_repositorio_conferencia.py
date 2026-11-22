"""Conversão dos dados do banco (formato PostgREST) para a entrada da pipeline de avaliação, sem rede."""

from datetime import date
from decimal import Decimal

from pipeline.conformidade import Criterio
from pipeline.unidades import CatalogoUnidades
from repositorio import conferencia as repo


def dados_falsos():
    return {
        "relatorio": {
            "id_relatorio": 1, "status_relatorio": "em_conferencia", "parecer_sugerido": None,
            "parecer_conclusivo": None, "id_amostra": 7,
            "amostra": {
                "codigo_interno": "70001", "codigo_externo": None,
                "data_hora_coleta": "2026-03-05T02:00:00+00:00",  # 23h do dia 4 em São Paulo
                "data_conclusao": None, "id_origem": None, "origem_amostra": None, "ponto_coleta": None,
                "id_ponto_coleta": None,
            },
        },
        "legislacoes": [{"ordem": 1, "id_legislacao": 1, "id_classe": None,
                         "legislacao": {"nome_legislacao": "CONAMA 430/2011"}, "classe_legislacao": None}],
        "resultados": [
            {"id_resultado": 100, "id_ensaio": 10, "resultado_original": "6.1", "operador_resultado": "=",
             "valor_numerico": 6.1, "valor_texto": None, "id_unidade": None, "status_resultado": "valido",
             "ensaio": {"codigo_ensaio": "239", "descricao": "Zinco total", "descricao_resumida": "Zinco",
                        "avalia_conformidade": True, "id_unidade": 1, "analito": "zinco",
                        "unidade_medida": {"sigla": "mg/L"}}},
            {"id_resultado": 101, "id_ensaio": 11, "resultado_original": "(coordenada)", "operador_resultado": None,
             "valor_numerico": None, "valor_texto": None, "id_unidade": None, "status_resultado": "nao_analitico",
             "ensaio": {"codigo_ensaio": "8438", "descricao": "Coordenadas", "descricao_resumida": None,
                        "avalia_conformidade": False, "id_unidade": None, "analito": None, "unidade_medida": None}},
        ],
        "avaliacoes": [],
        "alertas": [],
    }  # fmt: skip


def test_avaliar_converte_os_dados_do_banco(monkeypatch):
    pedidos = []

    def criterios(sb, ids_leg, ids_ensaio):
        pedidos.append((ids_leg, ids_ensaio))
        return [
            Criterio(
                5, 1, None, 10, None, None, 1, "maximo", valor_max=Decimal("5.0"), vigencia_inicio=date(2026, 3, 5)
            )
        ]

    monkeypatch.setattr(repo, "_criterios", criterios)
    monkeypatch.setattr(repo, "_conversoes", lambda sb: CatalogoUnidades())
    r = repo.avaliar(None, dados_falsos(), hoje=date(2026, 11, 22))
    assert pedidos == [([1], [10])]  # só ensaios avaliados
    # coleta às 23h de 04/03 em São Paulo: o critério que começa em 05/03 ainda não vale
    assert [(a["id_resultado"], a["status"]) for a in r.avaliacoes] == [(100, "sem_criterio")]
    assert r.ignorados == 1


def test_valor_numerico_do_banco_vira_decimal_sem_erro_binario(monkeypatch):
    monkeypatch.setattr(
        repo,
        "_criterios",
        lambda sb, ids_leg, ids_ensaio: [Criterio(5, 1, None, 10, None, None, 1, "maximo", valor_max=Decimal("6.1"))],
    )
    monkeypatch.setattr(repo, "_conversoes", lambda sb: CatalogoUnidades())
    r = repo.avaliar(None, dados_falsos(), hoje=date(2026, 11, 22))
    assert r.avaliacoes[0]["status"] == "atende"  # 6.1 ≤ 6.1 (float 6.1 não vira 6.0999...)
    assert r.parecer_conclusivo == "favoravel"
