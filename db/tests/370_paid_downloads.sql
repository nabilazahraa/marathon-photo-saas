-- 0037 and 0038 paid downloads: photo_downloadable is an invoker function with a pinned search path that
-- only the API may call, and the download guard uses it. Behaviour is tested in
-- apps/api/tests/test_paid_downloads_p6_054.py.
BEGIN;
DO $test$
DECLARE f regprocedure := to_regprocedure('marathon.photo_downloadable(uuid,uuid,uuid,uuid,uuid)');
BEGIN
  IF f IS NULL THEN RAISE EXCEPTION 'paid downloads require migration 0037'; END IF;
  IF (SELECT prosecdef FROM pg_proc WHERE oid = f)
    OR NOT EXISTS (SELECT 1 FROM pg_proc WHERE oid = f
      AND proconfig @> ARRAY['search_path=pg_catalog, pg_temp']) THEN
    RAISE EXCEPTION 'photo_downloadable must stay SECURITY INVOKER with a pinned search path';
  END IF;
  IF to_regclass('marathon.registration_email_changes') IS NULL THEN
    RAISE EXCEPTION 'paid downloads after withdrawal require migration 0038';
  END IF;
  IF has_function_privilege('public', f, 'EXECUTE')
    OR NOT has_function_privilege('marathon_app_role', f, 'EXECUTE')
    OR has_function_privilege('marathon_worker_role', f, 'EXECUTE')
    OR has_function_privilege('marathon_public_role', f, 'EXECUTE')
    OR has_function_privilege('marathon_identity_role', f, 'EXECUTE') THEN
    RAISE EXCEPTION 'photo_downloadable has the wrong callers';
  END IF;
  IF position('photo_downloadable' IN (SELECT prosrc FROM pg_proc
      WHERE oid = 'marathon.validate_download_event()'::regprocedure)) = 0 THEN
    RAISE EXCEPTION 'the download guard must use photo_downloadable';
  END IF;
END; $test$;
ROLLBACK;
