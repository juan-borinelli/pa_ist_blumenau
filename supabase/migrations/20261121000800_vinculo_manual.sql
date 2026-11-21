-- =====================================================================
-- 0008 · Vínculo manual amostra → cliente/ponto (decisão de 21/11/2026)
-- A exportação do UltraLIMS não traz cliente nem ponto por amostra.
-- O técnico escolhe o ponto no painel de vínculo (UC03); o ponto traz
-- cliente, origem/matriz padrão e legislações padrão. O sistema aprende
-- com cada vínculo para sugerir o próximo.
-- =====================================================================

-- Origem (e, por ela, a matriz) padrão do ponto: preenche a amostra no vínculo
alter table public.ponto_coleta
  add column id_origem_padrao integer references public.origem_amostra (id_origem);

-- Quem vinculou e como
alter table public.amostra
  add column vinculo_tipo text check (vinculo_tipo in ('manual', 'sugestao_confirmada')),
  add column vinculado_por uuid references public.usuario (id_usuario),
  add column vinculado_em timestamptz;

create or replace function public.fn_amostra_vinculo()
returns trigger language plpgsql
set search_path = public
as $$
begin
  if new.id_ponto_coleta is distinct from (case when tg_op = 'UPDATE' then old.id_ponto_coleta end) then
    if tg_op = 'UPDATE' and old.status_amostra <> 'importada' then
      raise exception 'O ponto só pode ser trocado antes da liberação do lote (amostra %)', old.codigo_interno;
    end if;
    new.vinculado_por := case when new.id_ponto_coleta is null then null else auth.uid() end;
    new.vinculado_em  := case when new.id_ponto_coleta is null then null else now() end;
    new.vinculo_tipo  := case when new.id_ponto_coleta is null then null else coalesce(new.vinculo_tipo, 'manual') end;
    if new.id_ponto_coleta is not null and new.id_origem is null then
      select id_origem_padrao into new.id_origem from ponto_coleta where id_ponto_coleta = new.id_ponto_coleta;
    end if;
  elsif tg_op = 'UPDATE' then
    new.vinculado_por := old.vinculado_por; new.vinculado_em := old.vinculado_em; new.vinculo_tipo := old.vinculo_tipo;
  end if;
  return new;
end $$;
revoke execute on function public.fn_amostra_vinculo() from anon, public;
create trigger trg_amostra_vinculo before insert or update on public.amostra
for each row execute function public.fn_amostra_vinculo();

-- Memória de vínculos: texto do UltraLIMS (descrição do ponto ou prefixo do
-- código externo) → ponto. Alimentada a cada vínculo confirmado.
create table public.ponto_alias (
  texto_normalizado  text primary key check (texto_normalizado = lower(texto_normalizado) and length(texto_normalizado) <= 200),
  id_ponto_coleta    integer not null references public.ponto_coleta (id_ponto_coleta),
  usos               integer not null default 1,
  criado_por         uuid default auth.uid() references public.usuario (id_usuario),
  atualizado_em      timestamptz not null default now()
);
comment on table public.ponto_alias is 'Sugestões do painel de vínculo. Sugestão nunca é aplicada sem o técnico confirmar.';

alter table public.ponto_alias enable row level security;
alter table public.ponto_alias force row level security;
create policy ponto_alias_ler on public.ponto_alias for select to authenticated
  using ((select public.tem_permissao('amostra.ver')));
create policy ponto_alias_inserir on public.ponto_alias for insert to authenticated
  with check ((select public.tem_permissao('lote.importar')));
create policy ponto_alias_alterar on public.ponto_alias for update to authenticated
  using ((select public.tem_permissao('lote.importar'))) with check ((select public.tem_permissao('lote.importar')));
create policy ponto_alias_apagar on public.ponto_alias for delete to authenticated
  using ((select public.tem_permissao('cadastro.cliente_ponto')));
revoke all on public.ponto_alias from anon;

create trigger aud_ponto_alias after insert or update or delete on public.ponto_alias
for each row execute function public.fn_auditar('texto_normalizado');

-- UC03 · Vincular várias amostras de uma vez ao mesmo ponto (painel em lote)
create or replace function public.vincular_amostras(p_ids integer[], p_id_ponto integer, p_tipo text default 'manual')
returns integer
language plpgsql security invoker
set search_path = public
as $$
declare v_qtd integer;
begin
  perform exigir('lote.importar');
  if not exists (select 1 from ponto_coleta where id_ponto_coleta = p_id_ponto and ativo) then
    raise exception 'Ponto % inexistente ou inativo', p_id_ponto;
  end if;
  update amostra set id_ponto_coleta = p_id_ponto, vinculo_tipo = p_tipo
   where id_amostra = any (p_ids) and status_amostra = 'importada';
  get diagnostics v_qtd = row_count;
  update pendencia_importacao
     set resolvida = true, resolucao = 'Vinculada ao ponto ' || p_id_ponto
   where id_amostra = any (p_ids) and tipo = 'amostra_sem_ponto' and not resolvida;
  return v_qtd;
end $$;
revoke execute on function public.vincular_amostras(integer[], integer, text) from anon, public;
grant execute on function public.vincular_amostras(integer[], integer, text) to authenticated;
