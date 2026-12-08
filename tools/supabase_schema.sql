-- 비상장 주식투자 도움 에이전트 · Supabase 데이터베이스 설계도
-- 수집(한국 수집기) → 적재(Supabase) → 조회(Streamlit 앱)
-- Supabase 화면 > SQL Editor 에 통째로 붙여 넣고 Run 을 누르면 됩니다. 여러 번 실행해도 안전합니다.

-- 1) 기업 정보 (DART 기업개황)
create table if not exists companies (
  corp_code  text primary key,
  corp_name  text,
  info       jsonb not null,
  fetched_at timestamptz not null default now()
);

-- 2) 공시 목록 (DART list.json)
create table if not exists disclosures (
  rcept_no   text primary key,
  corp_code  text not null,
  corp_name  text,
  report_nm  text,
  rcept_dt   text,
  raw        jsonb not null,
  fetched_at timestamptz not null default now()
);
create index if not exists disclosures_corp_date on disclosures (corp_code, rcept_dt desc);

-- 3) 재무 주요계정 (DART fnlttSinglAcnt.json)
create table if not exists financials (
  corp_code  text not null,
  bsns_year  text not null,
  reprt_code text not null,
  items      jsonb not null,
  fetched_at timestamptz not null default now(),
  primary key (corp_code, bsns_year, reprt_code)
);

-- 4) 증권신고서(지분증권) 제출 목록 (IPO 일정)
create table if not exists offerings (
  rcept_no   text primary key,
  rcept_dt   text,
  raw        jsonb not null,
  fetched_at timestamptz not null default now()
);

-- 5) 요청 대기열: 앱에서 목록에 없는 기업을 검색하면 요청이 쌓이고, 수집기가 처리
create table if not exists fetch_requests (
  id           bigint generated always as identity primary key,
  corp_code    text not null check (corp_code ~ '^[0-9]{8}$'),
  corp_name    text check (char_length(corp_name) <= 100),
  status       text not null default 'pending' check (status in ('pending', 'done', 'error')),
  requested_at timestamptz not null default now(),
  done_at      timestamptz,
  error        text
);
create index if not exists fetch_requests_pending on fetch_requests (status, requested_at);

-- 6) 수집 기록: 언제 수집했는지 (화면의 기준 시각 표시)
create table if not exists collector_runs (
  id              bigint generated always as identity primary key,
  started_at      timestamptz not null default now(),
  finished_at     timestamptz,
  companies       int default 0,
  new_disclosures int default 0,
  ok              boolean default false,
  note            text
);

-- 보안(RLS): 공개용 키(anon)는 읽기만 + 요청 대기열에 'pending' 요청 넣기만 허용
-- 비밀 키(service_role)는 수집기 전용이며 RLS를 거치지 않습니다.
alter table companies      enable row level security;
alter table disclosures    enable row level security;
alter table financials     enable row level security;
alter table offerings      enable row level security;
alter table fetch_requests enable row level security;
alter table collector_runs enable row level security;

drop policy if exists "read" on companies;
drop policy if exists "read" on disclosures;
drop policy if exists "read" on financials;
drop policy if exists "read" on offerings;
drop policy if exists "read" on fetch_requests;
drop policy if exists "read" on collector_runs;
drop policy if exists "request" on fetch_requests;

create policy "read" on companies      for select to anon using (true);
create policy "read" on disclosures    for select to anon using (true);
create policy "read" on financials     for select to anon using (true);
create policy "read" on offerings      for select to anon using (true);
create policy "read" on fetch_requests for select to anon using (true);
create policy "read" on collector_runs for select to anon using (true);
create policy "request" on fetch_requests for insert to anon
  with check (status = 'pending' and done_at is null and error is null);

-- 권한: 새 표가 API에 자동 공개되지 않는 설정이어도 동작하도록 명시
grant usage on schema public to anon, service_role;
grant select on companies, disclosures, financials, offerings, fetch_requests, collector_runs to anon;
grant insert (corp_code, corp_name) on fetch_requests to anon;
grant all on companies, disclosures, financials, offerings, fetch_requests, collector_runs to service_role;
grant usage, select on all sequences in schema public to service_role;
