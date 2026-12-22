-- =====================================================================
-- 0023 · Limite de pedidos de código de recuperação por e-mail
-- (auditoria de segurança de 04/12/2026, item 8). O Supabase Auth limita
-- um envio por conta a cada 60 s, mas a cota de e-mails do projeto e do
-- Gmail é de todos: sem limite no app, um anônimo inunda a caixa de um
-- funcionário e gasta a cota. Aqui: até 3 pedidos por e-mail por hora.
-- O limite vale para qualquer e-mail digitado (exista a conta ou não),
-- então a resposta não revela se a conta existe.
-- =====================================================================

create table public.envio_codigo (
  id_envio    bigint generated always as identity primary key,
  email_hash  text not null,
  quando      timestamptz not null default now()
);
create index envio_codigo_idx on public.envio_codigo (email_hash, quando desc);
comment on table public.envio_codigo is
  'Pedidos de código de recuperação (só o hash do e-mail). Linhas com mais de 1 dia são apagadas no próximo pedido.';

alter table public.envio_codigo enable row level security;
alter table public.envio_codigo force row level security;
-- sem políticas: só a função abaixo (security definer) lê e grava
revoke all on public.envio_codigo from anon, authenticated, public;

create or replace function public.pode_enviar_codigo(p_email text)
returns boolean
language plpgsql security definer
set search_path = public
as $$
declare v_hash text := hash_email(p_email);
begin
  perform pg_advisory_xact_lock(hashtext('envio_codigo:' || v_hash));
  delete from envio_codigo where quando < now() - interval '1 day';
  if (select count(*) from envio_codigo where email_hash = v_hash and quando > now() - interval '1 hour') >= 3 then
    return false;
  end if;
  insert into envio_codigo (email_hash) values (v_hash);
  return true;
end $$;
revoke execute on function public.pode_enviar_codigo(text) from public;
grant execute on function public.pode_enviar_codigo(text) to anon, authenticated;
