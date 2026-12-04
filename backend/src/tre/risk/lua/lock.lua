-- Lock an account ('DAILY' or 'MAX_DD'). MAX_DD is permanent and overrides DAILY.
-- KEYS[1] = risk hash   ARGV[1] = reason
-- Returns 1 if the lock changed, else 0. Mirrors RiskBook.lock.

local key = KEYS[1]
if redis.call('EXISTS', key) == 0 then
  return 0
end
local current = redis.call('HGET', key, 'locked') or ''
local reason = ARGV[1]
if current == 'MAX_DD' or current == reason then
  return 0
end
if reason == 'DAILY' and current ~= '' then
  return 0
end
redis.call('HSET', key, 'locked', reason)
return 1
