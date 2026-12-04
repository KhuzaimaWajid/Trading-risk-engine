-- A position closed: release its reserved risk, book its realized P&L, move the peak,
-- and lock the account if a limit is now broken (for example, a stop that filled
-- far below its price because the market gapped).
--
-- KEYS[1] = risk hash   ARGV[1] = released risk cents   ARGV[2] = realized P&L cents
-- Returns {balance, committed, peak, breach ('' | 'DAILY' | 'MAX_DD'), newly_locked (1/0)}
-- Mirrors RiskBook.apply_close.

local key = KEYS[1]
if redis.call('EXISTS', key) == 0 then
  return {0, 0, 0, 'NO_STATE', 0}
end

local f = redis.call('HMGET', key, 'sod_balance_c', 'balance_c', 'peak_c',
                     'daily_limit_c', 'dd_limit_c', 'committed_c', 'locked')
local sod, bal, peak = tonumber(f[1]), tonumber(f[2]), tonumber(f[3])
local daily_limit, dd_limit = tonumber(f[4]), tonumber(f[5])
local committed = tonumber(f[6]) - tonumber(ARGV[1])
local locked = f[7] or ''

if committed < 0 then
  committed = 0
end
bal = bal + tonumber(ARGV[2])
if bal > peak then
  peak = bal
end

local breach = ''
if peak - bal > dd_limit then
  breach = 'MAX_DD'
elseif sod - bal > daily_limit then
  breach = 'DAILY'
end

local newly = 0
if breach ~= '' and locked ~= 'MAX_DD' and locked ~= breach then
  locked = breach
  newly = 1
end

redis.call('HSET', key, 'committed_c', committed, 'balance_c', bal, 'peak_c', peak, 'locked', locked)
return {bal, committed, peak, breach, newly}
