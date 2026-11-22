"""UC14 · trilha de auditoria: diferença antes/depois, rótulos e busca por amostra (sem rede)."""

from datetime import date

import pytest

from pipeline.auditoria import alteracoes, exportacoes_dos_relatorios, ids_exportados, resumo, rotulo_acao
from repositorio import ErroNegocio
from repositorio import auditoria as repo


def test_alteracoes_so_campos_que_mudaram():
    antes = {"id": 1, "status": "em_conferencia", "parecer": None, "ativo": True}
    depois = {"id": 1, "status": "conferido", "parecer": "ok", "ativo": False}
    assert alteracoes(antes, depois) == [
        ("ativo", "sim", "não"),
        ("parecer", "", "ok"),
        ("status", "em_conferencia", "conferido"),
    ]


def test_alteracoes_na_criacao_e_na_exclusao():
    assert alteracoes(None, {"nome": "Têxtil", "email": None, "extra": {"b": 1}}) == [
        ("extra", "", '{"b": 1}'),
        ("nome", "", "Têxtil"),
    ]
    assert alteracoes({"nome": "Têxtil"}, None) == [("nome", "Têxtil", "")]


def test_resumo_de_update_e_de_evento():
    assert resumo({"acao": "UPDATE", "antes": {"a": 1, "b": 2}, "depois": {"a": 1, "b": 3}}) == "b"
    assert resumo({"acao": "UPDATE", "antes": {"a": 1}, "depois": {"a": 1}}) == "(sem mudança de valor)"
    assert resumo({"acao": "EXPORT", "detalhe": "2 relatório(s): 3, 4"}) == "2 relatório(s): 3, 4"
    assert rotulo_acao("LIMPEZA") == "limpeza automática (A10)"
    assert rotulo_acao("NOVA") == "NOVA"


@pytest.mark.parametrize(
    ("detalhe", "ids"),
    [("3 relatório(s): 10, 11, 12", {10, 11, 12}), ("1 relatório(s): 7", {7}), (None, set()), ("sem lista", set())],
)
def test_ids_exportados(detalhe, ids):
    assert ids_exportados(detalhe) == ids


def test_exportacoes_dos_relatorios():
    eventos = [{"detalhe": "2 relatório(s): 1, 2"}, {"detalhe": "1 relatório(s): 12"}]
    assert exportacoes_dos_relatorios(eventos, {2}) == [eventos[0]]  # 12 não casa com 2


# ---------------- repositório ----------------
class Consulta:
    def __init__(self, sb, tabela):
        self.sb, self.tabela, self.filtros = sb, tabela, []

    def select(self, *_):
        return self

    def order(self, *_, **__):
        return self

    def limit(self, n):
        self.filtros.append(("limit", n))
        return self

    def __getattr__(self, op):  # eq, in_, gte, lt
        def filtro(coluna, valor):
            self.filtros.append((op, coluna, valor))
            return self

        return filtro

    def execute(self):
        self.sb.consultas.append((self.tabela, self.filtros))
        self.data = self.sb.responder(self.tabela, dict((f[1], f[2]) for f in self.filtros if len(f) == 3))
        return self


class ClienteFalso:
    def __init__(self, responder):
        self.responder, self.consultas = responder, []

    def table(self, nome):
        return Consulta(self, nome)


def linha(i, entidade, id_entidade, quando, acao="UPDATE", detalhe=None):
    return {"id_auditoria": i, "quando": quando, "id_usuario": "u1", "acao": acao, "entidade": entidade,
            "id_entidade": id_entidade, "antes": None, "depois": None, "detalhe": detalhe}  # fmt: skip


@pytest.fixture(autouse=True)
def _permissao(monkeypatch):
    monkeypatch.setattr(repo, "exigir_permissao", lambda c: None if c == "auditoria.ver" else pytest.fail(c))


def test_busca_simples_respeita_periodo_no_fuso_e_filtros():
    sb = ClienteFalso(lambda t, f: [linha(1, "cliente", "3", "2026-11-21T10:00:00+00:00")])
    linhas, cortado = repo.buscar(sb, repo.Filtros(date(2026, 11, 21), date(2026, 11, 21), "u1", "cliente"))
    assert len(linhas) == 1 and not cortado
    [(tabela, filtros)] = sb.consultas
    assert tabela == "auditoria"
    assert ("gte", "quando", "2026-11-21T00:00:00-03:00") in filtros
    assert ("lt", "quando", "2026-11-22T00:00:00-03:00") in filtros
    assert ("eq", "id_usuario", "u1") in filtros and ("eq", "entidade", "cliente") in filtros


def test_busca_avisa_quando_passa_do_limite(monkeypatch):
    monkeypatch.setattr(repo, "LIMITE", 2)
    sb = ClienteFalso(lambda t, f: [linha(i, "cliente", "1", "2026-11-21T10:00:00+00:00") for i in range(3)])
    linhas, cortado = repo.buscar(sb, repo.Filtros(date(2026, 11, 21), date(2026, 11, 21)))
    assert len(linhas) == 2 and cortado


def test_busca_por_amostra_junta_registros_ligados_e_exportacoes():
    def responder(tabela, f):
        if tabela == "amostra":
            assert f["codigo_interno"] == "70002/2026"
            return [{"id_amostra": 5, "id_lote": 2}]
        if tabela == "resultado_ensaio":
            return [{"id_resultado": 100}, {"id_resultado": 101}]
        if tabela == "relatorio":
            return [{"id_relatorio": 9}]
        if tabela in ("pendencia_importacao", "alerta_desvio"):
            return []
        assert tabela == "auditoria"
        if f.get("acao") == "EXPORT":
            return [
                linha(50, "relatorio", None, "2026-11-21T15:00:00+00:00", "EXPORT", "2 relatório(s): 9, 90"),
                linha(51, "relatorio", None, "2026-11-21T16:00:00+00:00", "EXPORT", "1 relatório(s): 8"),
            ]
        return [linha(int(i), f["entidade"], i, f"2026-11-21T1{int(i) % 10}:00:00+00:00") for i in f["id_entidade"]]

    sb = ClienteFalso(responder)
    linhas, _ = repo.buscar(sb, repo.Filtros(date(2026, 11, 21), date(2026, 11, 21), codigo_amostra=" 70002/2026 "))
    assert {(x["entidade"], x["id_entidade"]) for x in linhas} == {
        ("amostra", "5"), ("lote_importacao", "2"), ("resultado_ensaio", "100"), ("resultado_ensaio", "101"),
        ("relatorio", "9"), ("relatorio", None),
    }  # fmt: skip
    assert [x["id_auditoria"] for x in linhas if x["acao"] == "EXPORT"] == [50]  # a do relatório 8 não entra
    quandos = [x["quando"] for x in linhas]
    assert quandos == sorted(quandos, reverse=True)


def test_busca_por_amostra_com_filtro_de_entidade():
    def responder(tabela, f):
        return {"amostra": [{"id_amostra": 5, "id_lote": 2}], "relatorio": [{"id_relatorio": 9}]}.get(tabela, [])

    sb = ClienteFalso(responder)
    repo.buscar(sb, repo.Filtros(date(2026, 11, 21), date(2026, 11, 21), entidade="amostra", codigo_amostra="1/2026"))
    na_auditoria = [dict((x[1], x[2]) for x in f if len(x) == 3) for t, f in sb.consultas if t == "auditoria"]
    assert [q["entidade"] for q in na_auditoria] == ["amostra"]  # nem lote, nem exportações


def test_amostra_inexistente():
    sb = ClienteFalso(lambda t, f: [])
    with pytest.raises(ErroNegocio, match="não encontrada"):
        repo.buscar(sb, repo.Filtros(date(2026, 11, 21), date(2026, 11, 21), codigo_amostra="999/2026"))


def test_periodo_invertido():
    with pytest.raises(ErroNegocio):
        repo.buscar(ClienteFalso(lambda t, f: []), repo.Filtros(date(2026, 11, 22), date(2026, 11, 21)))
