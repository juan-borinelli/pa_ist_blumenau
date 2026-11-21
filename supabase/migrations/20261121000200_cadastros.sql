-- =====================================================================
-- 0002 · Cadastros: clientes, pontos, matrizes, unidades, células, ensaios
-- =====================================================================

create table public.cliente (
  id_cliente     integer generated always as identity primary key,
  razao_social   text not null check (length(razao_social) between 2 and 150),
  nome_reduzido  text check (length(nome_reduzido) <= 60),
  cnpj           char(14) unique check (cnpj ~ '^[0-9]{14}$'),   -- só dígitos
  email          text check (length(email) <= 150),
  telefone       text check (length(telefone) <= 20),
  ativo          boolean not null default true
);

create table public.ponto_coleta (
  id_ponto_coleta  integer generated always as identity primary key,
  id_cliente       integer not null references public.cliente (id_cliente),
  codigo_ponto     text check (length(codigo_ponto) <= 30),
  nome_ponto       text not null check (length(nome_ponto) <= 150),
  descricao        text check (length(descricao) <= 300),
  endereco         text check (length(endereco) <= 200),
  complemento      text check (length(complemento) <= 100),
  bairro           text check (length(bairro) <= 100),
  cidade           text check (length(cidade) <= 100),
  uf               char(2) check (uf ~ '^[A-Z]{2}$'),
  latitude         numeric(9,6) check (latitude between -90 and 90),
  longitude        numeric(9,6) check (longitude between -180 and 180),
  ativo            boolean not null default true,
  unique (id_cliente, nome_ponto)
);
comment on column public.ponto_coleta.latitude is 'Coordenada do ponto. A coordenada lançada como ensaio 8438 no UltraLIMS é comparada com esta (pipeline, problema 3) e não é guardada em outro lugar.';

create table public.matriz (
  id_matriz    integer generated always as identity primary key,
  nome_matriz  text not null unique check (length(nome_matriz) <= 80)
);

create table public.origem_amostra (
  id_origem  integer generated always as identity primary key,
  id_matriz  integer not null references public.matriz (id_matriz),
  descricao  text not null check (length(descricao) <= 120),
  unique (id_matriz, descricao)
);

create table public.unidade_medida (
  id_unidade  integer generated always as identity primary key,
  sigla       text not null unique check (length(sigla) <= 20),
  nome        text check (length(nome) <= 80),
  ativo       boolean not null default true
);

-- Grafias diferentes da mesma unidade ("ug/L" = "µg/L"). Comparação por apelido normalizado.
create table public.unidade_alias (
  alias       text primary key check (alias = lower(alias)),
  id_unidade  integer not null references public.unidade_medida (id_unidade)
);

create table public.celula_realizacao (
  id_celula  integer generated always as identity primary key,
  sigla      text not null unique check (length(sigla) <= 20),
  descricao  text check (length(descricao) <= 100),
  ativo      boolean not null default true
);

create table public.ensaio (
  id_ensaio            integer generated always as identity primary key,
  codigo_ensaio        text not null unique check (length(codigo_ensaio) <= 20),   -- código do UltraLIMS
  descricao            text not null,
  descricao_resumida   text check (length(descricao_resumida) <= 60),
  analito              text check (length(analito) <= 120),   -- nome normalizado: agrupa códigos do mesmo analito
  tipo_ensaio          text check (length(tipo_ensaio) <= 50),
  categoria            text not null default 'analitico'
                       check (categoria in ('analitico', 'controle_qualidade', 'administrativo', 'metadado_campo')),
  avalia_conformidade  boolean not null default true,
  id_unidade           integer references public.unidade_medida (id_unidade),
  id_celula            integer references public.celula_realizacao (id_celula),
  situacao_cadastro    text not null default 'ativo' check (situacao_cadastro in ('ativo', 'pendente_revisao')),
  ativo                boolean not null default true,
  check (categoria = 'analitico' or not avalia_conformidade)
);
comment on column public.ensaio.categoria is 'analitico = avaliado contra legislação; controle_qualidade (ex.: 16307 SVOC) e administrativo (ex.: 11455 descarte) são ignorados; metadado_campo (8437 foto, 8438 coordenadas) é tratado à parte.';
comment on column public.ensaio.situacao_cadastro is 'pendente_revisao = criado automaticamente na importação por ser desconhecido; o Coordenador completa (UC10).';
create index ensaio_analito_idx on public.ensaio (analito);
