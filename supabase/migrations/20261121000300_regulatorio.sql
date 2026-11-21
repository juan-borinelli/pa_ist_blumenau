-- =====================================================================
-- 0003 · Regulatório: órgãos, legislações, classes, critérios,
--        conversões de unidade, legislações padrão do ponto, correlações
-- =====================================================================
create extension if not exists btree_gist;

create table public.orgao_emissor (
  id_orgao  integer generated always as identity primary key,
  sigla     text not null unique check (length(sigla) <= 20),
  nome      text check (length(nome) <= 150)
);

create table public.legislacao (
  id_legislacao         integer generated always as identity primary key,
  nome_legislacao       text not null unique check (length(nome_legislacao) <= 120),  -- ex.: 'CONAMA 430/2011'
  numero_legislacao     text check (length(numero_legislacao) <= 40),
  descricao             text,
  id_orgao              integer references public.orgao_emissor (id_orgao),   -- FK na legislação (corrigido)
  data_inicio_vigencia  date,
  data_fim_vigencia     date,
  ativo                 boolean not null default true,
  check (data_fim_vigencia is null or data_fim_vigencia >= data_inicio_vigencia)
);

-- 1:N como no conceitual: cada classe pertence a uma legislação
create table public.classe_legislacao (
  id_classe      integer generated always as identity primary key,
  id_legislacao  integer not null references public.legislacao (id_legislacao),
  nome_classe    text not null check (length(nome_classe) <= 80),
  descricao      text,
  ativo          boolean not null default true,
  unique (id_legislacao, nome_classe),
  unique (id_legislacao, id_classe)          -- alvo das FKs compostas abaixo
);

create table public.criterio_regulatorio (
  id_criterio          integer generated always as identity primary key,
  id_legislacao        integer not null references public.legislacao (id_legislacao),
  id_classe            integer,                         -- nulo = 'Sem classe'
  id_ensaio            integer not null references public.ensaio (id_ensaio),
  id_matriz            integer references public.matriz (id_matriz),        -- nulo = qualquer matriz
  id_origem            integer references public.origem_amostra (id_origem), -- nulo = qualquer origem
  id_unidade           integer not null references public.unidade_medida (id_unidade),  -- unidade da legislação
  tipo_limite          text not null check (tipo_limite in ('faixa', 'maximo', 'minimo', 'qualitativo', 'composto')),
  valor_min_permitido  numeric,
  min_estrito          boolean not null default false,  -- true = "superior a" (>), false = "no mínimo" (>=)
  valor_max_permitido  numeric,
  max_estrito          boolean not null default false,  -- true = "inferior a" (<), false = "até" (<=)
  valor_qualitativo    text,                            -- ex.: 'Ausente'
  valor_min_alarme     numeric,
  valor_max_alarme     numeric,
  texto_vmp            text not null,                   -- como a lei/UltraLIMS escreve: 'até 15,00'
  texto_detalhado      text,
  parecer_favoravel    text,
  parecer_desfavoravel text,
  vigencia_inicio      date not null,
  vigencia_fim         date,
  ativo                boolean not null default true,
  foreign key (id_legislacao, id_classe) references public.classe_legislacao (id_legislacao, id_classe),
  check (vigencia_fim is null or vigencia_fim >= vigencia_inicio),
  check (
    (tipo_limite = 'faixa'       and valor_min_permitido is not null and valor_max_permitido is not null
                                 and valor_min_permitido <= valor_max_permitido) or
    (tipo_limite = 'maximo'      and valor_max_permitido is not null and valor_min_permitido is null) or
    (tipo_limite = 'minimo'      and valor_min_permitido is not null and valor_max_permitido is null) or
    (tipo_limite = 'qualitativo' and valor_qualitativo is not null) or
    (tipo_limite = 'composto')
  ),
  -- mesma combinação não pode ter duas vigências sobrepostas
  exclude using gist (
    id_legislacao with =,
    (coalesce(id_classe, 0)) with =,
    id_ensaio with =,
    (coalesce(id_matriz, 0)) with =,
    (coalesce(id_origem, 0)) with =,
    daterange(vigencia_inicio, vigencia_fim, '[]') with &&
  ) where (ativo)
);
comment on table public.criterio_regulatorio is 'Um critério por (legislação, classe, ensaio, matriz, origem, vigência). Nunca editar um critério já usado: encerrar a vigência e criar outro.';
create index criterio_busca_idx on public.criterio_regulatorio (id_legislacao, id_ensaio);

-- Conversões permitidas para COMPARAÇÃO (o relatório continua na unidade do ensaio)
create table public.conversao_unidade (
  id_unidade_origem   integer not null references public.unidade_medida (id_unidade),
  id_unidade_destino  integer not null references public.unidade_medida (id_unidade),
  fator               numeric not null check (fator > 0),   -- valor_destino = valor_origem * fator
  aprovado_por        uuid references public.usuario (id_usuario),
  aprovado_em         timestamptz not null default now(),
  primary key (id_unidade_origem, id_unidade_destino),
  check (id_unidade_origem <> id_unidade_destino)
);

-- Legislações aplicadas automaticamente às amostras do ponto (A4)
create table public.ponto_legislacao_padrao (
  id_ponto_coleta  integer not null references public.ponto_coleta (id_ponto_coleta),
  ordem            smallint not null check (ordem between 1 and 3),
  id_legislacao    integer not null references public.legislacao (id_legislacao),
  id_classe        integer,
  primary key (id_ponto_coleta, ordem),
  unique (id_ponto_coleta, id_legislacao),
  foreign key (id_legislacao, id_classe) references public.classe_legislacao (id_legislacao, id_classe)
);

-- Correlações entre ensaios (A8): valor do analito_menor deve ser <= valor do analito_maior
create table public.regra_correlacao (
  id_regra        integer generated always as identity primary key,
  analito_menor   text not null,
  analito_maior   text not null,
  descricao       text not null,
  ativo           boolean not null default true,
  unique (analito_menor, analito_maior)
);
