-- Favori ve okundu işaretleri. Supabase > SQL Editor'da bir kez çalıştırılır.
create table if not exists public.marks (
  user_id uuid not null default auth.uid() references auth.users (id) on delete cascade,
  kind text not null check (kind in ('favs', 'read')),
  url text not null check (url like 'https://%' and length(url) <= 600),
  primary key (user_id, kind, url)
);

-- Herkes yalnızca kendi işaretlerini görür, ekler ve siler.
alter table public.marks enable row level security;
revoke all on public.marks from anon, authenticated;
grant select, insert, delete on public.marks to authenticated;
grant select on public.marks to anon; -- girişsiz istek boş liste alır (günlük uyanık tutma isteği)

drop policy if exists "kendi isaretlerini gorur" on public.marks;
drop policy if exists "kendi isaretini ekler" on public.marks;
drop policy if exists "kendi isaretini siler" on public.marks;
create policy "kendi isaretlerini gorur" on public.marks for select to authenticated using ((select auth.uid()) = user_id);
create policy "kendi isaretini ekler" on public.marks for insert to authenticated with check ((select auth.uid()) = user_id);
create policy "kendi isaretini siler" on public.marks for delete to authenticated using ((select auth.uid()) = user_id);

-- "Hesabımı sil": kullanıcı yalnızca kendi hesabını silebilir; işaretleri de silinir.
create or replace function public.delete_account() returns void
language sql security definer set search_path = '' as $$
  delete from auth.users where id = (select auth.uid());
$$;
revoke all on function public.delete_account() from public, anon;
grant execute on function public.delete_account() to authenticated;
