-- Start a new risk day: start-of-day balance = current balance; a daily lock is lifted
-- (a max-drawdown failure is not). Safe to call many times: it only rolls forward.
--
-- KEYS[1] = risk hash   ARGV[1] = new risk day YYYY-MM-DD
-- Returns {rolled (1/0), old_day, old_sod, balance, peak, unlocked (1/0)}
-- Mirrors RiskBook.roll_day.

local key = KEYS[1]
local new_day = ARGV[1]
if redis.call('EXISTS', key) == 0 then
  return {0, '', 0, 0, 0, 0}
end

local f = redis.call('HMGET', key, 'day', 'sod_balance_c', 'balance_c', 'peak_c', 'locked')
local old_day = f[1] or ''
local sod, bal, peak = tonumber(f[2]), tonumber(f[3]), tonumber(f[4])
local locked = f[5] or ''

if new_day <= old_day then
  return {0, old_day, sod, bal, peak, 0}
end

local unlocked = 0
if locked == 'DAILY' then
  locked = ''
  unlocked = 1
end
redis.call('HSET', key, 'day', new_day, 'sod_balance_c', bal, 'locked', locked)
return {1, old_day, sod, bal, peak, unlocked}
