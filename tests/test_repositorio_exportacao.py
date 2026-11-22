"""UC07 · repositório da exportação: só aprovados, auditoria antes do arquivo, período no fuso de SP (sem rede)."""

import io
from datetime import date

import pytest
from openpyxl import load_workbook

from repositorio import ErroNegocio
from repositorio import exportacao as repo
from tests.test_repositorio_conferencia import dados_falsos


class Consulta:
    def __init__(self, dados):
        self.data = dados

    def select(self, *_):
        return self

    def in_(self, *_):
        return self

    def execute(self):
        return self


class ClienteFalso:
    def __init__(self):
        self.eventos = []

    def table(self, nome):
        assert nome == "usuario"
        return Consulta([{"id_usuario": "g", "nome": "Gerente Teste"}])

    def rpc(self, nome, params):
        self.eventos.append((nome, params))
        return Consulta(None)


def aprovado():
    d = dados_falsos()
    d["relatorio"] |= {
        "status_relatorio": "aprovado", "parecer_final": "Os resultados atendem.", "parecer_conclusivo": "favoravel",
        "aprovado_por": "g", "aprovado_em": "2026-11-22T01:00:00+00:00",
    }  # fmt: skip
    d["relatorio"]["amostra"]["ponto_coleta"] = {"nome_ponto": "Saída da ETE", "cliente": {"nome_reduzido": "Têxtil"}}
    d["avaliacoes"] = [
        {"id_resultado": 100, "id_legislacao": 1, "status": "nao_atende", "motivo": None, "id_criterio": 5,
         "criterio_regulatorio": {"texto_vmp": "até 5,0"}},
    ]  # fmt: skip
    return d


@pytest.fixture
def exportador(monkeypatch):
    monkeypatch.setattr(repo, "exigir_permissao", lambda c: None)
    monkeypatch.setattr(repo, "dados_do_relatorio", lambda sb, i: aprovado())


def test_exporta_e_registra_na_auditoria(exportador):
    sb = ClienteFalso()
    wb = load_workbook(io.BytesIO(repo.exportar(sb, [1])))
    assert sb.eventos == [
        ("registrar_evento", {"p_acao": "EXPORT", "p_entidade": "relatorio", "p_detalhe": "1 relatório(s): 1"})
    ]
    res = [[c.value for c in row] for row in wb["Resultados"].iter_rows(min_row=2)]
    assert [(r[5], r[9], r[11], r[12]) for r in res] == [
        ("239", "CONAMA 430/2011", "até 5,0", "Não atende"),
        ("8438", None, None, "Não avaliado"),  # célula vazia; coordenada só aparece como '(coordenada)'
    ]
    assert res[1][7] == "(coordenada)"
    par = [c.value for c in wb["Pareceres"][2]]
    assert (par[7], par[8], par[9]) == ("Os resultados atendem.", "Gerente Teste", "21/11/2026")  # 22h em SP


def test_so_aprovados(exportador, monkeypatch):
    em_conferencia = dados_falsos()
    monkeypatch.setattr(repo, "dados_do_relatorio", lambda sb, i: em_conferencia)
    sb = ClienteFalso()
    with pytest.raises(ErroNegocio, match="aprovados"):
        repo.exportar(sb, [1])
    assert sb.eventos == []  # nada registrado, nada entregue


@pytest.mark.parametrize(("ids", "erro"), [([], "ao menos um"), (list(range(201)), "no máximo")])
def test_limites(exportador, ids, erro):
    with pytest.raises(ErroNegocio, match=erro):
        repo.exportar(ClienteFalso(), ids)


def test_periodo_no_fuso_de_sao_paulo():
    assert repo.limites_do_periodo(date(2026, 11, 1), date(2026, 11, 21)) == (
        "2026-11-01T00:00:00-03:00",
        "2026-11-22T00:00:00-03:00",
    )
