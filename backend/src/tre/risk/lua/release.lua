-- Give back a reservation (the order was not saved, so its risk must not stay reserved).
-- KEYS[1] = risk hash   ARGV[1] = risk in cents
-- Returns the new committed cents, or -1 if the account has no state.
-- Mirrors RiskBook.release.

local key = KEYS[1]
if redis.call('EXISTS', key) == 0 then
  return -1
end
local committed = tonumber(redis.call('HGET', key, 'committed_c')) - tonumber(ARGV[1])
if committed < 0 then
  committed = 0
end
redis.call('HSET', key, 'committed_c', committed)
return committed
