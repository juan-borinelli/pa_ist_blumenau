-- =====================================================================
-- 0013 · UC12 · Nova versão de critério (encerra a vigência do atual e cria
-- o novo numa transação) e conversão de unidade sempre aprovada por quem
-- está logado (não se forja aprovador).
-- =====================================================================

create or replace function public.nova_versao_criterio(p_id_criterio integer, p_novo jsonb)
returns integer
language plpgsql security invoker
set search_path = public
as $$
declare
  v_antigo criterio_regulatorio%rowtype;
  v_inicio date := (p_novo->>'vigencia_inicio')::date;
  v_id integer;
begin
  perform exigir('regulatorio.editar');
  select * into v_antigo from criterio_regulatorio where id_criterio = p_id_criterio;
  if not found then
    raise exception 'Critério % não encontrado', p_id_criterio;
  end if;
  if v_inicio is null or v_inicio <= v_antigo.vigencia_inicio then
    raise exception 'A nova versão precisa começar depois de %', to_char(v_antigo.vigencia_inicio, 'DD/MM/YYYY');
  end if;
  if v_antigo.vigencia_fim is not null and v_antigo.vigencia_fim < v_inicio - 1 then
    raise exception 'O critério atual já terminou em %: cadastre um critério novo', to_char(v_antigo.vigencia_fim, 'DD/MM/YYYY');
  end if;

  -- só vigencia_fim muda: fn_criterio_imutavel aceita mesmo em critério já usado
  update criterio_regulatorio set vigencia_fim = v_inicio - 1 where id_criterio = p_id_criterio;

  insert into criterio_regulatorio (
    id_legislacao, id_classe, id_ensaio, id_matriz, id_origem, id_unidade, tipo_limite,
    valor_min_permitido, min_estrito, valor_max_permitido, max_estrito, valor_qualitativo,
    valor_min_alarme, valor_max_alarme, texto_vmp, parecer_favoravel, parecer_desfavoravel,
    vigencia_inicio, vigencia_fim)
  values (
    v_antigo.id_legislacao, v_antigo.id_classe, v_antigo.id_ensaio, v_antigo.id_matriz, v_antigo.id_origem,
    (p_novo->>'id_unidade')::integer, p_novo->>'tipo_limite',
    (p_novo->>'valor_min_permitido')::numeric, coalesce((p_novo->>'min_estrito')::boolean, false),
    (p_novo->>'valor_max_permitido')::numeric, coalesce((p_novo->>'max_estrito')::boolean, false),
    p_novo->>'valor_qualitativo',
    (p_novo->>'valor_min_alarme')::numeric, (p_novo->>'valor_max_alarme')::numeric,
    p_novo->>'texto_vmp', p_novo->>'parecer_favoravel', p_novo->>'parecer_desfavoravel',
    v_inicio, (p_novo->>'vigencia_fim')::date)
  returning id_criterio into v_id;
  return v_id;
end $$;
revoke execute on function public.nova_versao_criterio(integer, jsonb) from anon, public;
grant execute on function public.nova_versao_criterio(integer, jsonb) to authenticated;

create or replace function public.fn_conversao_aprovador()
returns trigger language plpgsql
set search_path = public
as $$
begin
  new.aprovado_por := auth.uid();
  new.aprovado_em := now();
  return new;
end $$;
create trigger trg_conversao_aprovador before insert or update on public.conversao_unidade
for each row execute function public.fn_conversao_aprovador();
revoke execute on function public.fn_conversao_aprovador() from anon, public;
