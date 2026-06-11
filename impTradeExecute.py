import MetaTrader5 as mt5
import pandas as pd
import datetime as dt
from datetime import UTC
import numpy as np
import pytz
from enum import Enum
import time

#just change timeframe candle fetch values, deviation, magic numbers, time for 1st 2nd 4th hours, position size values and symbol 
#11-14 done
#Do correct recounting closed trades logic????

class State(Enum):
    WAITING_FOR_TRADING_SESSION_START=0
    DECIDED_TO_TRADE_FIRST_HALF_HOUR_DOJI=6
    DECIDED_TO_TRADE_FIRST_HALF_HOUR_NORMAL=7
    MEAN_REV_ENTERED=8
    MEAN_REV_EXITED=9

class Addon_state(Enum):
    NOT_ELIGIBLE=0
    SEARCHING=1
    ENTERED=2
    EXITED=3



mt5.initialize()

symbol="US100.cash"

current_time=None
tick_dt=None

timezone = pytz.timezone("Etc/UTC")

tick=None

#testing vars
spec_res=None
#magic numbers
mean_rev_long_magic=1
mean_rev_short_magic=2
addon_long_magic=3
addon_short_magic=4

#timestamps
time_first_half_hour=dt.time(16, 30)
time_start_session=dt.time(17, 0)
time_hour_one_done=dt.time(18, 0)
time_hour_two_done=dt.time(19, 0)
time_hour_four_done=dt.time(21,0)

#states or variables
first_half_open=0 
first_half_close=0 
first_half_high=0 
first_half_low=0 
first_half_range=0 
first_half_body=0 
first_half_body_mid=0 
is_first_half_stats_marked=False 
trades_direction=""
meanrev_tp=0
meanrev_sl=0
mean_rev_ent=0
addon_tp=0
addon_sl=0
addon_ent=0
session_high=-np.inf 
session_low=np.inf 
session_open=0 
state=State.WAITING_FOR_TRADING_SESSION_START
addon_state=Addon_state.NOT_ELIGIBLE
mean_rev_lots=0
mean_rev_ticket=None
addon_lots=0
addon_ticket=None

last_tick_time_msc=0
candle17=None
candle18=None

def fetchTick(): 
    global symbol   
    return mt5.symbol_info_tick(symbol)

def open_position(trade_direction, lots, magic, price, tp, sl):
    global symbol
    
    volume=lots
    symbol_info = mt5.symbol_info(symbol)
    lot_step = symbol_info.volume_step
    min_lot = symbol_info.volume_min
    max_lot = symbol_info.volume_max
    volume = round(volume / lot_step) * lot_step
    volume = max(min_lot, min(volume, max_lot))

    ord_type=-1
    if trade_direction =="long":
        ord_type=mt5.ORDER_TYPE_BUY
    elif trade_direction=="short":
        ord_type=mt5.ORDER_TYPE_SELL
    
    request = { 
        "action" : mt5.TRADE_ACTION_DEAL,
        "symbol" : symbol,
        "price" : price,
        "tp" : tp,
        "sl" : sl,
        "deviation": 500, 
        "volume" : volume,
        "type" : ord_type, 
        "type_filling" : mt5.ORDER_FILLING_IOC,
        "magic": magic
    }

    result=mt5.order_send(request)
    return result

def close_position(trade_direction, lots, trade_id, price):
    volume=lots
    global symbol
    ord_type=-1
    if trade_direction =="long":
        ord_type=mt5.ORDER_TYPE_SELL
    elif trade_direction=="short":
        ord_type=mt5.ORDER_TYPE_BUY
    request = { 
        "action" : mt5.TRADE_ACTION_DEAL,
        "symbol": symbol,
        "position": trade_id,
        "price" : price,
        "deviation" : 50,
        "volume" : volume,
        "type" : ord_type, 
        "type_filling" : mt5.ORDER_FILLING_IOC
    }
    result=mt5.order_send(request)
    return result

# the following are incomplete functions
def reconcile_states():
    #first search for current open trades annd set states/variables if any
    global tick_dt, mean_rev_ent, mean_rev_lots, mean_rev_ticket, meanrev_sl, meanrev_tp, addon_ent, addon_lots, addon_ticket, addon_sl, trades_direction, addon_tp, state, addon_state, symbol
    all_positions=mt5.positions_get(symbol=symbol)
    if all_positions is None:
        pass
    else:
        for position in all_positions:
            if position.magic in (mean_rev_long_magic, mean_rev_short_magic):
                mean_rev_ent=position.price_open
                mean_rev_lots=position.volume
                mean_rev_ticket=position.ticket
                trades_direction="long" if position.type==mt5.ORDER_TYPE_BUY else "short"
                if trades_direction == "long":
                    meanrev_tp = mean_rev_ent * 1.003
                    meanrev_sl = mean_rev_ent * 0.997
                else:
                    meanrev_tp = mean_rev_ent * 0.997
                    meanrev_sl = mean_rev_ent * 1.003
                state=State.MEAN_REV_ENTERED
                addon_state=Addon_state.SEARCHING
                print("mean rev open\n")
            elif position.magic in (addon_long_magic, addon_short_magic):
                addon_ent=position.price_open
                addon_lots=position.volume
                addon_ticket=position.ticket
                trades_direction="long" if position.type==mt5.ORDER_TYPE_BUY else "short"
                if trades_direction == "long":
                    addon_tp = addon_ent * 1.003
                    addon_sl = addon_ent * 0.997
                else:
                    addon_tp = addon_ent * 0.997
                    addon_sl = addon_ent * 1.003
                addon_state=Addon_state.ENTERED
                print("addon open\n")
    #then look in today's trade history (date and magic no.) and set state/ variable if any
    now = tick_dt
    todays_start= now.replace(hour=0, minute=0, second=0, microsecond=0)
    #store tickets of open mean rev and addon
    meanposid=None
    addonposid=None

    all_performed_pos=mt5.history_deals_get(todays_start, now)
    if all_performed_pos:
        for position in all_performed_pos:
            if position is None:
                pass
            else:
                if position.magic in (mean_rev_long_magic, mean_rev_short_magic):
                    meanposid=position.position_id
                elif position.magic in (addon_long_magic, addon_short_magic):
                    addonposid=position.position_id
        #now check for positions
        for position in all_performed_pos:
            if position is None:
                pass
            else:
                if position.magic==0 and position.position_id==meanposid:
                    state=State.MEAN_REV_EXITED
                    print("closed mean rev exist")
                elif position.magic==0 and position.position_id==addonposid:
                    addon_state=Addon_state.EXITED
                    print("closed addon exists")

def reconcile_session_variables():
    global symbol, time_first_half_hour, time_hour_one_done, time_hour_two_done, time_hour_four_done, first_half_body, first_half_body_mid, first_half_close, first_half_open, first_half_high, first_half_low, is_first_half_stats_marked, first_half_range, session_open, session_low, session_high
    candle=None
    global candle17, candle18
    #for pre sessions highs and lows
    if not is_first_half_stats_marked:
        candle=mt5.copy_rates_from_pos(symbol, mt5.TIMEFRAME_M30, 0, 10)
        candle=pd.DataFrame(candle)
        candle['time'] = pd.to_datetime(candle['time'], unit='s')
        # Filter only 4:30 candle
        candle = candle[candle['time'].dt.time == time_first_half_hour]
        
        if not candle.empty:
            candle=candle.iloc[0]
            first_half_open=candle['open']
            first_half_high=candle['high']
            first_half_low=candle['low']
            first_half_close=candle['close']
            first_half_range=first_half_high-first_half_low
            first_half_body=abs(first_half_open-first_half_close)
            first_half_body_mid=(first_half_open+first_half_close)/2
            is_first_half_stats_marked=True
            
    #for during session (for first 2 hrs) highs and lows
    if time_start_session <= current_time <= time_hour_two_done:
        candle17=mt5.copy_rates_from_pos(symbol, mt5.TIMEFRAME_H1, 0, 10)
        candle17=pd.DataFrame(candle17)
        candle17['time'] = pd.to_datetime(candle17['time'], unit='s')
        # Filter only 17:00 candle
        candle17 = candle17[candle17['time'].dt.time == time_start_session]
        if session_open==0 and not candle17.empty:
            candle17s=candle17.iloc[0]
            session_open=candle17s['open']
    if (time_start_session <= current_time <= time_hour_one_done) and candle17 is not None and not candle17.empty:
        candle17c=candle17.iloc[0]
        session_low=candle17c['low']
        session_high=candle17c['high']
    if time_hour_one_done <= current_time <= time_hour_two_done:
        candle18=mt5.copy_rates_from_pos(symbol, mt5.TIMEFRAME_H1, 0, 10)
        candle18=pd.DataFrame(candle18)
        candle18['time'] = pd.to_datetime(candle18['time'], unit='s')
        # Filter only 17:00 candle
        candle18 = candle18[candle18['time'].dt.time == time_hour_one_done]
        if not candle18.empty and candle17 is not None:
            candle18=candle18.iloc[0]
            if(candle18['low']<session_low):
                session_low=candle18['low']
            if(candle18['high']>session_high):
                session_high=candle18['high']
        
def trade_decisions():
    global spec_res, mean_rev_long_magic, mean_rev_short_magic, addon_long_magic, addon_short_magic, time_first_half_hour, time_hour_one_done, time_hour_two_done, time_hour_four_done, first_half_body, first_half_body_mid,first_half_close, first_half_open, first_half_high, first_half_low, is_first_half_stats_marked, first_half_range, session_open, session_low, session_high, mean_rev_ent, mean_rev_lots, mean_rev_ticket, meanrev_sl, meanrev_tp, addon_ent, addon_lots, addon_ticket, addon_sl, trades_direction, addon_tp, state, addon_state, symbol
    symbol_info = mt5.symbol_info(symbol)
    digits = symbol_info.digits
    if ((0.003*tick.bid<first_half_range) 
        and (state==State.WAITING_FOR_TRADING_SESSION_START)):

        if first_half_range>=10*first_half_body:
            state=State.DECIDED_TO_TRADE_FIRST_HALF_HOUR_DOJI
        elif first_half_range<10*first_half_body:
            state=State.DECIDED_TO_TRADE_FIRST_HALF_HOUR_NORMAL
    #mean rev short entry condition
    if ((state==State.DECIDED_TO_TRADE_FIRST_HALF_HOUR_DOJI 
        and (first_half_high-first_half_body_mid)>=(first_half_body_mid-first_half_low)) 

        or (state==State.DECIDED_TO_TRADE_FIRST_HALF_HOUR_NORMAL 
        and (first_half_close>first_half_open))):

        trades_direction="short"
        mean_rev_ent=tick.bid
        mean_rev_lots=(100/0.003)/tick.bid
        result=open_position(trades_direction, mean_rev_lots, mean_rev_short_magic, tick.bid, mean_rev_ent*0.997, mean_rev_ent*1.003)
        time.sleep(0.5)
        if(result.retcode==mt5.TRADE_RETCODE_DONE):
            print("pos opened")
            mean_rev_ticket=result.deal
            state=State.MEAN_REV_ENTERED
            addon_state=Addon_state.SEARCHING
    #mean rev long entry condition
    elif ((state==State.DECIDED_TO_TRADE_FIRST_HALF_HOUR_DOJI 
          and (first_half_high-first_half_body_mid)<(first_half_body_mid-first_half_low)) 

          or (state==State.DECIDED_TO_TRADE_FIRST_HALF_HOUR_NORMAL 
          and (first_half_close<first_half_open))):
        
        trades_direction="long"
        mean_rev_ent=tick.bid
        mean_rev_lots=(100/0.003)/tick.bid
        result=open_position(trades_direction, mean_rev_lots, mean_rev_long_magic, tick.bid, mean_rev_ent*1.003, mean_rev_ent*0.997)
        time.sleep(0.5)
        if(result.retcode==mt5.TRADE_RETCODE_DONE):
            mean_rev_ticket=result.deal
            state=State.MEAN_REV_ENTERED
            addon_state=Addon_state.SEARCHING
    #mean rev 2 hour time exit
    elif (current_time>=time_hour_two_done and state==State.MEAN_REV_ENTERED 
        and ((trades_direction=="long" and (session_high-session_open)>(session_open-session_low))
             
        or (trades_direction=="short" and (session_high-session_open)<(session_open-session_low)))):
        result=close_position(trades_direction, mean_rev_lots, mean_rev_ticket, tick.bid)
        spec_res=result
        if(result.retcode==mt5.TRADE_RETCODE_DONE):
            state=State.MEAN_REV_EXITED
    #addon long entry condition
    if (current_time<=time_hour_one_done 
       and addon_state==Addon_state.SEARCHING 
       and trades_direction=="long" 
       and tick.bid<=mean_rev_ent*0.999):
        
        addon_ent=tick.bid
        addon_lots=(100/0.003)/tick.bid
        result=open_position(trades_direction, addon_lots, addon_long_magic, tick.bid, addon_ent*1.003, addon_ent*0.997)
        time.sleep(0.5)
        if(result.retcode==mt5.TRADE_RETCODE_DONE):
            addon_ticket=result.deal
            addon_state=Addon_state.ENTERED
    #addon short entry condition
    elif (current_time<=time_hour_one_done 
          and addon_state==Addon_state.SEARCHING 
          and trades_direction=="short" 
          and tick.bid>=mean_rev_ent*1.001):
        
        addon_ent=tick.bid
        addon_lots=(100/0.003)/tick.bid
        result=open_position(trades_direction, addon_lots, addon_short_magic, tick.bid, addon_ent*0.997, addon_ent*1.003)
        time.sleep(0.5)
        if(result.retcode==mt5.TRADE_RETCODE_DONE):
            addon_ticket=result.deal
            addon_state=Addon_state.ENTERED
    if current_time>time_hour_four_done:
        #close any current positions
        all_positions=mt5.positions_get(symbol=symbol)
        if all_positions:
            for position in all_positions:
                #mean revs close
                if position.magic in (mean_rev_long_magic, mean_rev_short_magic):
                    ticket=position.ticket
                    direction = "long" if position.type == mt5.ORDER_TYPE_BUY else "short"
                    result=close_position(direction, position.volume, ticket, tick.bid)
                    spec_res=result
                    if(result.retcode==mt5.TRADE_RETCODE_DONE):
                        state=State.MEAN_REV_EXITED
                elif position.magic in (addon_long_magic, addon_short_magic):
                    ticket=position.ticket
                    direction = "long" if position.type == mt5.ORDER_TYPE_BUY else "short"
                    result=close_position(direction, position.volume, ticket, tick.bid)
                    spec_res=result
                    if(result.retcode==mt5.TRADE_RETCODE_DONE):
                        addon_state=Addon_state.EXITED
        #reset to initial states
        first_half_open=0 
        first_half_close=0 
        first_half_high=0 
        first_half_low=0 
        first_half_range=0 
        first_half_body=0 
        first_half_body_mid=0 
        is_first_half_stats_marked=False 
        trades_direction=""
        meanrev_tp=0
        meanrev_sl=0
        mean_rev_ent=0
        addon_tp=0
        addon_sl=0
        addon_ent=0
        session_high=-np.inf 
        session_low=np.inf 
        session_open=0 
        state=State.WAITING_FOR_TRADING_SESSION_START
        addon_state=Addon_state.NOT_ELIGIBLE
        mean_rev_lots=0
        mean_rev_ticket=None
        addon_lots=0
        addon_ticket=None

def trade_manager():
    global time_first_half_hour, time_hour_one_done, time_hour_two_done, time_hour_four_done, tick, tick_dt, last_tick_time_msc, current_time, state
    while True:
        tick=fetchTick()
        if tick is None:
            continue
        if tick.time_msc == last_tick_time_msc:
            continue
        last_tick_time_msc = tick.time_msc
        tick_dt = dt.datetime.fromtimestamp(tick.time, tz=timezone)
        current_time = tick_dt.time()

        print("Time:", current_time)
        print("State:", state)
        print("addon state: ", addon_state)
        print("Range:", first_half_range)
        print("Range limit:", 0.01 * tick.bid)
        print("Session high/low:", session_high, session_low)
        print("Direction:", trades_direction)

        if  time_start_session <= current_time <= time_hour_four_done.replace(minute=(time_hour_four_done.minute)+2):
            #functions run
            reconcile_states()
            reconcile_session_variables()
            trade_decisions()
        time.sleep(0.2)

#trade_manager()