-- =====================================================================
-- 0001 · Segurança: cargos, permissões, usuários, configuração,
--        auditoria e controle de tentativas de login
-- Hierarquia: técnico (1) < coordenador (2) < gerente técnico (3).
-- Um cargo tem toda permissão cujo nivel_minimo <= seu nível.
-- =====================================================================

create table public.cargo (
  id_cargo  smallint primary key,
  codigo    text not null unique,
  nome      text not null,
  nivel     smallint not null unique check (nivel between 1 and 3)
);
comment on table public.cargo is 'Cargos hierárquicos. Quem tem nível maior herda as permissões dos níveis menores.';

create table public.permissao (
  codigo        text primary key check (codigo ~ '^[a-z_]+\.[a-z_]+$'),
  descricao     text not null,
  nivel_minimo  smallint not null references public.cargo (nivel)
);
comment on table public.permissao is 'Permissão = ação do sistema. O código Python e as políticas RLS perguntam por permissão, nunca por cargo.';

create table public.usuario (
  id_usuario             uuid primary key references auth.users (id) on delete restrict,
  nome                   text not null check (length(nome) between 2 and 150),
  matricula              text check (length(matricula) <= 30),
  registro_profissional  text check (length(registro_profissional) <= 30),
  funcao                 text check (length(funcao) <= 80),
  id_cargo               smallint not null references public.cargo (id_cargo),
  ativo                  boolean not null default true,
  criado_em              timestamptz not null default now()
);
comment on table public.usuario is 'Substitui PROFISSIONAL. E-mail e senha ficam só no Supabase Auth (sem duplicar dado pessoal). Desativar em vez de apagar, para preservar a auditoria.';

create table public.configuracao (
  chave      text primary key,
  valor      jsonb not null,
  descricao  text not null
);

-- ---------------------------------------------------------------------
-- Funções de autorização (lidas pelas políticas RLS)
-- ---------------------------------------------------------------------
create or replace function public.nivel_usuario()
returns smallint
language sql stable security definer
set search_path = public
as $$
  select c.nivel
  from usuario u
  join cargo c on c.id_cargo = u.id_cargo
  where u.id_usuario = (select auth.uid()) and u.ativo;
$$;

create or replace function public.tem_permissao(p_codigo text)
returns boolean
language sql stable security definer
set search_path = public
as $$
  select coalesce(
    (select p.nivel_minimo from permissao p where p.codigo = p_codigo) <= nivel_usuario(),
    false
  );
$$;

create or replace function public.config(p_chave text)
returns jsonb
language sql stable security definer
set search_path = public
as $$
  select valor from configuracao where chave = p_chave;
$$;

-- Permissões do usuário logado (o app carrega no login)
create or replace function public.minhas_permissoes()
returns setof text
language sql stable security definer
set search_path = public
as $$
  select codigo from permissao where nivel_minimo <= coalesce(nivel_usuario(), 0);
$$;

-- ---------------------------------------------------------------------
-- Auditoria (somente inserção, escrita por trigger)
-- ---------------------------------------------------------------------
create table public.auditoria (
  id_auditoria  bigint generated always as identity primary key,
  quando        timestamptz not null default now(),
  id_usuario    uuid,
  acao          text not null,           -- INSERT, UPDATE, DELETE ou evento do app (LOGIN, EXPORT...)
  entidade      text not null,
  id_entidade   text,
  antes         jsonb,
  depois        jsonb,
  detalhe       text
);
create index auditoria_entidade_idx on public.auditoria (entidade, id_entidade);
create index auditoria_quando_idx on public.auditoria (quando desc);

create or replace function public.fn_auditar()
returns trigger
language plpgsql security definer
set search_path = public
as $$
declare
  v_pk text := tg_argv[0];
  v_id text;
begin
  v_id := coalesce(to_jsonb(new) ->> v_pk, to_jsonb(old) ->> v_pk);
  insert into auditoria (id_usuario, acao, entidade, id_entidade, antes, depois)
  values ((select auth.uid()), tg_op, tg_table_name, v_id,
          case when tg_op <> 'INSERT' then to_jsonb(old) end,
          case when tg_op <> 'DELETE' then to_jsonb(new) end);
  return coalesce(new, old);
end $$;

-- Eventos do app que o banco não vê (login, exportação, acesso negado)
create or replace function public.registrar_evento(p_acao text, p_entidade text, p_id text default null, p_detalhe text default null)
returns void
language plpgsql security definer
set search_path = public
as $$
begin
  if auth.uid() is null then
    raise exception 'Evento exige usuário autenticado';
  end if;
  if p_acao not in ('LOGIN', 'LOGOUT', 'EXPORT', 'ACESSO_NEGADO', 'IMPORT_PREVIA') then
    raise exception 'Ação de evento inválida: %', p_acao;
  end if;
  insert into auditoria (id_usuario, acao, entidade, id_entidade, detalhe)
  values (auth.uid(), p_acao, p_entidade, p_id, left(p_detalhe, 500));
end $$;

-- ---------------------------------------------------------------------
-- Tentativas de login (força bruta). Contador por e-mail (hash),
-- porque com o Streamlit todas as chamadas saem do mesmo IP.
-- ---------------------------------------------------------------------
create table public.tentativa_login (
  id_tentativa  bigint generated always as identity primary key,
  email_hash    text not null,
  sucesso       boolean not null,
  quando        timestamptz not null default now()
);
create index tentativa_login_idx on public.tentativa_login (email_hash, quando desc);

create or replace function public.hash_email(p_email text)
returns text language sql immutable
as $$ select encode(sha256(convert_to(lower(trim(p_email)), 'UTF8')), 'hex'); $$;

create or replace function public.login_bloqueado(p_email text)
returns boolean
language sql stable security definer
set search_path = public
as $$
  with ultimo_sucesso as (
    select max(quando) as q from tentativa_login
    where email_hash = hash_email(p_email) and sucesso
  )
  select count(*) >= 5
  from tentativa_login t, ultimo_sucesso u
  where t.email_hash = hash_email(p_email)
    and not t.sucesso
    and t.quando > greatest(now() - interval '15 minutes', coalesce(u.q, '-infinity'));
$$;

-- Falha: chamada antes do login (anon)
create or replace function public.registrar_falha_login(p_email text)
returns void
language sql security definer
set search_path = public
as $$
  insert into tentativa_login (email_hash, sucesso) values (hash_email(p_email), false);
$$;

-- Sucesso: só o próprio usuário autenticado (impede que alguém "zere" o contador de outro)
create or replace function public.registrar_login_sucesso()
returns void
language plpgsql security definer
set search_path = public
as $$
declare v_email text;
begin
  select email into v_email from auth.users where id = auth.uid();
  if v_email is null then raise exception 'Usuário não autenticado'; end if;
  insert into tentativa_login (email_hash, sucesso) values (hash_email(v_email), true);
  insert into auditoria (id_usuario, acao, entidade) values (auth.uid(), 'LOGIN', 'usuario');
end $$;
