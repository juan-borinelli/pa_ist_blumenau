-- =====================================================================
-- 0018 · Etapa 10 (operação): auditoria sem coordenada (LGPD), limpeza
-- diária (A10) com registro na auditoria e agendamento pelo pg_cron.
--
-- A coordenada lançada no UltraLIMS (8438) fica só até o vínculo (0012) e
-- na pendência coordenada_divergente até 30 dias depois de resolvida. Mas o
-- fn_auditar copiava a linha inteira para auditoria.antes/depois, e a
-- auditoria não é apagada: a coordenada ficava lá para sempre. Agora o
-- trigger mascara esses campos e as linhas já gravadas são corrigidas.
-- =====================================================================

create or replace function public.mascarar_auditoria(p_tabela text, p_linha jsonb)
returns jsonb
language sql immutable
set search_path = public
as $$
  select case
    when p_linha is null then null
    when p_tabela = 'amostra' and p_linha ->> 'coordenada_coleta' is not null
      then jsonb_set(p_linha, '{coordenada_coleta}', '"(coordenada)"')
    when p_tabela = 'pendencia_importacao' and p_linha ->> 'tipo' = 'coordenada_divergente'
         and p_linha ->> 'valor_original' is not null
      then jsonb_set(p_linha, '{valor_original}', '"(coordenada)"')
    else p_linha
  end
$$;
revoke execute on function public.mascarar_auditoria(text, jsonb) from anon, public, authenticated;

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
          case when tg_op <> 'INSERT' then mascarar_auditoria(tg_table_name, to_jsonb(old)) end,
          case when tg_op <> 'DELETE' then mascarar_auditoria(tg_table_name, to_jsonb(new)) end);
  return coalesce(new, old);
end $$;

-- linhas já gravadas
update public.auditoria
   set antes = public.mascarar_auditoria(entidade, antes),
       depois = public.mascarar_auditoria(entidade, depois)
 where entidade in ('amostra', 'pendencia_importacao')
   and (antes is distinct from public.mascarar_auditoria(entidade, antes)
        or depois is distinct from public.mascarar_auditoria(entidade, depois));

-- ---------------------------------------------------------------------
-- A10 · devolve o que apagou e registra na auditoria (UC14 mostra se rodou)
-- ---------------------------------------------------------------------
drop function public.limpar_dados_temporarios();
create function public.limpar_dados_temporarios()
returns jsonb
language plpgsql security definer
set search_path = public
as $$
declare
  v_pendencias int;
  v_coordenadas int;
  v_tentativas int;
  v_resumo jsonb;
begin
  update pendencia_importacao set valor_original = null
   where resolvida and resolvida_em < now() - interval '30 days' and valor_original is not null;
  get diagnostics v_pendencias = row_count;

  update amostra a set coordenada_coleta = null
    from lote_importacao l
   where l.id_lote = a.id_lote and a.coordenada_coleta is not null
     and l.status_lote in ('cancelado', 'rejeitado') and l.criado_em < now() - interval '30 days';
  get diagnostics v_coordenadas = row_count;

  delete from tentativa_login where quando < now() - interval '90 days';
  get diagnostics v_tentativas = row_count;

  v_resumo := jsonb_build_object('pendencias', v_pendencias, 'coordenadas', v_coordenadas,
                                 'tentativas_login', v_tentativas);
  insert into auditoria (id_usuario, acao, entidade, detalhe)
  values ((select auth.uid()), 'LIMPEZA', 'sistema', v_resumo::text);
  return v_resumo;
end $$;
revoke execute on function public.limpar_dados_temporarios() from anon, public, authenticated;

-- Agendamento diário às 03:00 de Brasília (06:00 UTC). No Supabase o pg_cron
-- existe; num Postgres sem ele (testes locais) só avisa.
do $$
begin
  if exists (select 1 from pg_available_extensions where name = 'pg_cron') then
    create extension if not exists pg_cron with schema pg_catalog;
    perform cron.schedule('ist-limpeza-diaria', '0 6 * * *', 'select public.limpar_dados_temporarios()');
  else
    raise notice 'pg_cron indisponível: agende public.limpar_dados_temporarios() por fora';
  end if;
end $$;
