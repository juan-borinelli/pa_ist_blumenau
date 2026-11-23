"""A7 · alertas a partir dos dados do banco (formato PostgREST), sem rede."""

from decimal import Decimal

from pipeline.historico import ParametrosDesvio
from repositorio import historico as repo
from tests.test_repositorio_conferencia import dados_falsos


def com_ponto():
    d = dados_falsos()
    d["relatorio"]["amostra"]["id_ponto_coleta"] = 4
    return d


def historico_falso(valores, unidade=1, op="=", aprovada=True):
    return [
        {"id_resultado": i, "codigo_amostra": f"6000{i}", "data_hora_coleta": f"2026-02-0{i + 1}T12:00:00+00:00",
         "operador": op, "valor": v, "id_unidade": unidade, "unidade": "mg/L", "aprovada": aprovada}
        for i, v in enumerate(valores)
    ]  # fmt: skip


def test_alerta_do_zinco_contra_o_historico_do_ponto(monkeypatch):
    pedidos = []

    def historico(sb, id_ponto, analito, ate, meses):
        pedidos.append((id_ponto, analito, ate.isoformat(), meses))
        return historico_falso([2.0, 2.5, 1.5])

    monkeypatch.setattr(repo, "historico", historico)
    [(id_resultado, alerta)] = repo.alertas_do_relatorio(None, com_ponto(), ParametrosDesvio())
    assert pedidos == [(4, "zinco", "2026-03-05T02:00:00+00:00", 6)]  # só o zinco; antes da coleta
    assert id_resultado == 100
    assert (alerta.media, alerta.n_historico, alerta.valor) == (Decimal("2"), 3, Decimal("6.1"))


def test_unidade_do_ensaio_quando_o_resultado_nao_tem(monkeypatch):
    monkeypatch.setattr(repo, "historico", lambda *a: historico_falso([2.0, 2.5, 1.5], unidade=9))
    assert repo.alertas_do_relatorio(None, com_ponto(), ParametrosDesvio()) == []  # histórico em outra unidade


def test_historico_ainda_nao_aprovado_nao_gera_alerta(monkeypatch):
    monkeypatch.setattr(repo, "historico", lambda *a: historico_falso([2.0, 2.5, 1.5], aprovada=False))
    assert repo.alertas_do_relatorio(None, com_ponto(), ParametrosDesvio()) == []


def test_sem_ponto_ou_sem_data_nao_ha_alerta(monkeypatch):
    monkeypatch.setattr(repo, "historico", lambda *a: historico_falso([2.0, 2.5, 1.5]))
    assert repo.alertas_do_relatorio(None, dados_falsos(), ParametrosDesvio()) == []
    d = com_ponto()
    d["relatorio"]["amostra"]["data_hora_coleta"] = None
    assert repo.alertas_do_relatorio(None, d, ParametrosDesvio()) == []
