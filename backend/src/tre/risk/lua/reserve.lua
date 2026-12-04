-- Check today's limits and reserve an order's worst-case loss, in one atomic step.
-- Redis runs a script without interleaving any other command, so two orders that
-- arrive at the same moment cannot both pass on the same remaining room.
--
-- KEYS[1] = risk hash   ARGV[1] = risk in cents (>= 0)   ARGV[2] = risk day YYYY-MM-DD
-- Returns {ok (1/0), reason, committed_cents, room_cents}
-- Mirrors RiskBook.reserve in tre/risk/book.py.

local key = KEYS[1]
local risk = tonumber(ARGV[1])
local day = ARGV[2]

if redis.call('EXISTS', key) == 0 then
  return {0, 'NO_STATE', 0, 0}
end

local f = redis.call('HMGET', key, 'day', 'sod_balance_c', 'balance_c', 'peak_c',
                     'daily_limit_c', 'dd_limit_c', 'committed_c', 'locked')
local committed = tonumber(f[7])

if f[1] ~= day then
  return {0, 'STALE_DAY', committed, 0}
end
if f[8] and f[8] ~= '' then
  return {0, 'LOCKED', committed, 0}
end

local sod, bal, peak = tonumber(f[2]), tonumber(f[3]), tonumber(f[4])
local daily_limit, dd_limit = tonumber(f[5]), tonumber(f[6])
local daily_room = daily_limit - (sod - bal) - committed
local dd_room = dd_limit - (peak - bal) - committed

if risk > daily_room then
  return {0, 'DAILY_LIMIT', committed, daily_room}
end
if risk > dd_room then
  return {0, 'MAX_DRAWDOWN', committed, dd_room}
end

committed = committed + risk
redis.call('HSET', key, 'committed_c', committed)
return {1, 'OK', committed, math.min(daily_room, dd_room) - risk}
