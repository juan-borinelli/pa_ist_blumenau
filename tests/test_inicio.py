"""Início · fila de trabalho: cartões por permissão, consultas só de contagem e a página (AppTest, sem rede)."""

from pathlib import Path

from streamlit.testing.v1 import AppTest

from main import PAGINAS
from repositorio import inicio as repo
from tests.test_app import _auth


class Contador:
    """Cliente falso: grava a cadeia de chamadas e devolve `count`."""

    def __init__(self, count=3):
        self.chamadas = []
        self.count = count

    def __getattr__(self, nome):
        if nome in ("or_", "filter"):
            raise AssertionError(f".{nome}() é proibido")

        def metodo(*args, **kwargs):
            self.chamadas.append((nome, args, kwargs))
            return self

        return metodo

    @property
    def not_(self):
        self.chamadas.append(("not_", (), {}))
        return self

    def execute(self):
        return self


def test_cartoes_seguem_as_permissoes():
    tecnico = repo.cartoes_visiveis(frozenset({"amostra.ver", "lote.importar"}))
    assert [c.chave for c in tecnico] == ["pendencias"]
    coordenador = repo.cartoes_visiveis(
        frozenset({"amostra.ver", "lote.importar", "lote.liberar", "relatorio.conferir"})
    )
    assert [c.chave for c in coordenador] == ["pendencias", "lotes", "em_conferencia", "devolvidos", "alertas"]
    assert repo.cartoes_visiveis(frozenset({"amostra.ver"})) == []


def test_cada_cartao_leva_a_uma_pagina_com_a_mesma_permissao():
    paginas = {p.arquivo: p for p in PAGINAS}
    for c in repo.CARTOES:
        assert c.pagina in paginas, c.chave
        assert paginas[c.pagina].permissao == c.permissao, c.chave
        assert paginas[c.pagina].titulo == c.rotulo_link, c.chave
    assert set(repo.CONSULTAS) == {c.chave for c in repo.CARTOES}


def test_toda_consulta_so_conta_linhas():
    for chave in repo.CONSULTAS:
        sb = Contador()
        assert repo.contar(sb, chave, nivel=2) == 3
        selects = [c for c in sb.chamadas if c[0] == "select"]
        assert selects and all(c[2] == {"count": "exact", "head": True} for c in selects), chave


def test_pendencias_respeitam_o_nivel_e_o_lote_aguardando():
    sb = Contador()
    repo.contar(sb, "pendencias", nivel=1)
    filtros = [(n, a) for n, a, _ in sb.chamadas if n in ("eq", "lte")]
    assert filtros == [
        ("eq", ("resolvida", False)),
        ("lte", ("nivel_resolucao", 1)),
        ("eq", ("lote_importacao.status_lote", "aguardando_liberacao")),
    ]


def test_alertas_so_abertos_de_relatorio_em_conferencia():
    sb = Contador()
    repo.contar(sb, "alertas", nivel=2)
    assert ("table", ("alerta_desvio",), {}) in sb.chamadas
    filtros = [(n, a) for n, a, _ in sb.chamadas if n == "eq"]
    assert filtros == [
        ("eq", ("status_alerta", "aberto")),
        ("eq", ("resultado_ensaio.amostra.relatorio.status_relatorio", "em_conferencia")),
    ]


def test_devolvidos_exigem_observacao():
    sb = Contador()
    repo.contar(sb, "devolvidos", nivel=2)
    nomes = [n for n, _, _ in sb.chamadas]
    assert nomes[nomes.index("not_") + 1] == "is_"
    assert ("is_", ("observacao_devolucao", "null"), {}) in sb.chamadas


def test_contagem_vazia_vira_zero():
    assert repo.contar(Contador(count=None), "lotes", nivel=1) == 0


# ---------------- página ----------------
MAIN = str(Path(__file__).parent.parent / "main.py")
COORDENADOR = {"amostra.ver", "lote.importar", "lote.liberar", "relatorio.conferir", "relatorio.exportar"}


def _inicio(monkeypatch, permissoes, contar):
    import login

    monkeypatch.setattr(login, "cliente", lambda: object())
    monkeypatch.setattr(repo, "contar", contar)
    at = AppTest.from_file(MAIN, default_timeout=10)
    at.session_state["_auth"] = _auth(permissoes, nivel=2)
    return at.run()


def test_inicio_mostra_os_cartoes_do_cargo(monkeypatch):
    numeros = {"pendencias": 4, "lotes": 1, "em_conferencia": 2, "devolvidos": 0, "alertas": 3}
    at = _inicio(monkeypatch, COORDENADOR, lambda sb, chave, nivel: numeros[chave])
    assert not at.exception and not at.error
    assert {m.label: m.value for m in at.metric} == {
        "Pendências para resolver": "4",
        "Lotes aguardando liberação": "1",
        "Relatórios em conferência": "2",
        "Devolvidos pelo Gerente": "0",
        "Alertas de desvio sem ciência": "3",
    }
    assert not at.success


def test_inicio_sem_nada_pendente_avisa(monkeypatch):
    at = _inicio(monkeypatch, COORDENADOR, lambda sb, chave, nivel: 0)
    assert "Nada esperando" in at.success[0].value


def test_inicio_com_erro_mostra_so_o_codigo_e_mantem_os_outros(monkeypatch):
    def contar(sb, chave, nivel):
        if chave == "alertas":
            raise RuntimeError("detalhe interno que não pode aparecer")
        return 1

    at = _inicio(monkeypatch, COORDENADOR, contar)
    assert not at.exception
    valores = {m.label: m.value for m in at.metric}
    assert valores["Alertas de desvio sem ciência"] == "—"
    assert valores["Lotes aguardando liberação"] == "1"
    assert len(at.error) == 1
    assert "código" in at.error[0].value and "detalhe interno" not in at.error[0].value
