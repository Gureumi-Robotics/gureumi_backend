-- 로그인 성공 시 마지막 로그인 시각을 기록하는 데 필요한 권한
GRANT UPDATE (last_login_at) ON TABLE public.users TO gureumi_app;
