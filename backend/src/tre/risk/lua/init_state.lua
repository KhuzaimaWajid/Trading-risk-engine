-- Write an account's full risk state (computed from Postgres by tre/risk/reconcile.py).
-- Without force, an existing state is kept: live reservations must not be overwritten.
--
-- KEYS[1] = risk hash
-- ARGV = day, sod_balance_c, balance_c, peak_c, daily_limit_c, dd_limit_c,
--        committed_c, locked, force ('1' or '0')
-- Returns 1 if written, 0 if an existing state was kept.

local key = KEYS[1]
if redis.call('EXISTS', key) == 1 and ARGV[9] ~= '1' then
  return 0
end
redis.call('DEL', key)
redis.call('HSET', key,
  'day', ARGV[1],
  'sod_balance_c', ARGV[2],
  'balance_c', ARGV[3],
  'peak_c', ARGV[4],
  'daily_limit_c', ARGV[5],
  'dd_limit_c', ARGV[6],
  'committed_c', ARGV[7],
  'locked', ARGV[8])
return 1
