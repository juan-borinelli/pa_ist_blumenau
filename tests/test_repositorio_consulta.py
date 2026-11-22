"""UC04 · busca: texto do usuário só por filtros parametrizados (nunca .or_/.filter), período em SP."""

from datetime import date

import pytest

from repositorio import consulta as repo


@pytest.mark.parametrize(
    ("texto", "termo"),
    [
        ("118420/2025", "118420/2025"),
        (" 39851.BNU.2025 ", "39851.BNU.2025"),
        ("70001),status.eq.aprovada", "70001status.eq.aprovada"),  # vírgula e parênteses somem; ponto é do código
        ("%_*", None),
        ("", None),
        ("9" * 60, "9" * 40),
    ],
)
def test_termo_de_codigo(texto, termo):
    assert repo.termo_de_codigo(texto) == termo


class Gravador:
    def __init__(self):
        self.chamadas = []
        self.data = []

    def __getattr__(self, nome):
        if nome in ("or_", "filter"):
            raise AssertionError(f".{nome}() com texto do usuário é proibido")

        def metodo(*args, **kwargs):
            self.chamadas.append((nome, args))
            return self

        return metodo


def test_buscar_monta_so_filtros_parametrizados():
    g = Gravador()
    g.table = lambda nome: g  # type: ignore[method-assign]
    repo.buscar(g, codigo="7000", ids_ponto_do_cliente=[1, 2], inicio=date(2026, 3, 1), fim=date(2026, 3, 31),
                situacoes=["aprovada", "inexistente"])  # fmt: skip
    filtros = [c for c in g.chamadas if c[0] in ("ilike", "eq", "in_", "gte", "lt")]
    assert filtros == [
        ("ilike", ("codigo_interno", "%7000%")),
        ("in_", ("id_ponto_coleta", [1, 2])),
        ("gte", ("data_hora_coleta", "2026-03-01T00:00:00-03:00")),
        ("lt", ("data_hora_coleta", "2026-04-01T00:00:00-03:00")),
        ("in_", ("status_amostra", ["aprovada"])),  # situação desconhecida é descartada
    ]


def test_cliente_sem_pontos_nao_consulta():
    g = Gravador()
    g.table = lambda nome: g  # type: ignore[method-assign]
    assert repo.buscar(g, ids_ponto_do_cliente=[]) == []
    assert not [c for c in g.chamadas if c[0] == "execute"]
