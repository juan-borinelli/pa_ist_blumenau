-- =====================================================================
-- 0014 · UC13 (opção a, decisão de 21/11/2026): o Gerente convida pelo
-- painel do Supabase (Authentication → Users) e o app dá nome e cargo.
-- O app não lê auth.users; estas funções expõem só id e e-mail, e só a
-- quem tem usuario.gerenciar. O e-mail continua morando só no Auth.
-- =====================================================================

create or replace function public.contas_sem_cadastro()
returns table (id uuid, email text, criado_em timestamptz, confirmado boolean)
language plpgsql stable security definer
set search_path = public
as $$
begin
  perform exigir('usuario.gerenciar');
  return query
    select u.id, u.email::text, u.created_at, u.email_confirmed_at is not null
    from auth.users u
    where not exists (select 1 from public.usuario p where p.id_usuario = u.id)
    order by u.created_at;
end $$;
revoke execute on function public.contas_sem_cadastro() from anon, public;
grant execute on function public.contas_sem_cadastro() to authenticated;

create or replace function public.emails_dos_usuarios()
returns table (id_usuario uuid, email text, ultimo_login timestamptz)
language plpgsql stable security definer
set search_path = public
as $$
begin
  perform exigir('usuario.gerenciar');
  return query
    select p.id_usuario, u.email::text, u.last_sign_in_at
    from public.usuario p join auth.users u on u.id = p.id_usuario;
end $$;
revoke execute on function public.emails_dos_usuarios() from anon, public;
grant execute on function public.emails_dos_usuarios() to authenticated;
