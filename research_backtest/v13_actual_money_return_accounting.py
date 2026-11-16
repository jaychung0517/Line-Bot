"""V1.3 research-only actual-share, percent and TWD accounting.

Keeps structural R0 and realized net R for pattern studies, but DOES NOT
rank opportunities by R alone or size each trade to a fixed risk in NTD.
An owner-specified fixed principal buys whole shares (including odd lots),
and every real/simulated sell order pays its OWN commission and stock tax.

This module is NOT a new OHLCV execution simulator: historical T+1 entries,
E0..E4 actual fill events and corporate-action share changes must be
supplied and verified by the calling replay. NO_ENTRY, RIGHT_CENSORED,
halted/unknown fills are not translated into zero returns.
"""
from __future__ import annotations
from dataclasses import dataclass
import math
from typing import Sequence

MAIN_EXIT_IDS = (
    "E0_EMA5","E0_EMA10",
    "E1_EMA5","E1_EMA10",
    "E2_EMA5","E2_EMA10",
    "E3_EMA5","E3_EMA10","E4_NONE",
)
LEGACY_E3_IDS=("E3_LEGACY_EMA5","E3_LEGACY_EMA10")
ALL_EXIT_IDS=MAIN_EXIT_IDS+LEGACY_E3_IDS
STUDY_STATUS="EXPLORATORY_ONLY_UNVERIFIED_FILLS_RIGHTS_PIT"
DEFAULT_MAX_EXPOSURE_FRACTION=1.0


@dataclass(frozen=True)
class TaiwanCostAssumption:
    """Explicit SCENARIO, not user broker's confirmed contract.

    Fee in NTD per BUY/SELL ORDER = max(minimum, notional * rate * discount).
    Optional ceil-to-NTD is conservative; actual broker fee rounding,
    minimums, odd-lot mechanics and tax exemptions MUST be checked.
    Cash equity assumed 0.3% sell tax, not day-trade tax.
    """
    list_commission_rate: float = .001425
    commission_discount: float = .28
    minimum_order_commission_ntd: float = 20.0
    sell_stock_tax_rate: float = .003
    round_commission_up_to_ntd: bool = True

    def validate(self):
        vals=(self.list_commission_rate,self.commission_discount,
              self.minimum_order_commission_ntd,self.sell_stock_tax_rate)
        if any(not math.isfinite(x) for x in vals):
            raise ValueError("Nonfinite cost assumption")
        if not 0<=self.list_commission_rate<.02 or not 0<=self.commission_discount<=1:
            raise ValueError("Unreasonable commission parameters")
        if not 0<=self.minimum_order_commission_ntd<10000 or not 0<=self.sell_stock_tax_rate<.1:
            raise ValueError("Unreasonable minimum/tax")
        return self

    def commission(self, notional: float)->float:
        self.validate()
        if not math.isfinite(notional) or notional<=0:
            raise ValueError("Invalid buy/sell notional")
        v=max(self.minimum_order_commission_ntd,
              notional*self.list_commission_rate*self.commission_discount)
        return float(math.ceil(v-1e-10)) if self.round_commission_up_to_ntd else v

    def buy_cash(self,shares:int,price:float)->float:
        return shares*price+self.commission(shares*price)

    def sell_cash(self,shares:int,price:float)->float:
        gross=shares*price
        return gross-self.commission(gross)-gross*self.sell_stock_tax_rate


def _valid_price(price:float)->float:
    try:p=float(price)
    except (TypeError,ValueError,OverflowError) as exc:
        raise ValueError("Invalid price") from exc
    if not math.isfinite(p) or p<=0:raise ValueError("Invalid positive price")
    return p


def affordable_shares(fixed_principal_ntd:float,entry_price:float,
                      costs:TaiwanCostAssumption,
                      *, e3_exact_quarters:bool=False)->dict:
    """No risk-based sizing. Principal includes buy commission; unspent cash kept."""
    costs.validate()
    price=_valid_price(entry_price)
    principal=float(fixed_principal_ntd)
    if not math.isfinite(principal) or principal<=0:
        raise ValueError("Fixed principal must be positive")
    possible=math.floor(principal/price)
    while possible>0 and costs.buy_cash(possible,price)>principal+1e-7:
        possible-=1
    if e3_exact_quarters:
        # To actually sell 25%, then 25%, then remaining 50%, original shares
        # must be divisible by four. Odd-lot trades allowed, not fractional shares.
        possible=4*(possible//4)
    if possible<=0:
        return {"status":"UNINVESTABLE_INSUFFICIENT_PRINCIPAL_OR_E3_SHARES",
                "shares":0,"buy_cash_ntd":0.0,
                "unused_principal_ntd":principal,"has_odd_lot":False,
                "exact_e3_split_feasible":False}
    outlay=costs.buy_cash(possible,price)
    if outlay>principal+1e-7:raise AssertionError("Principal overspent")
    return {
        "status":"SHARES_AFFORDABLE_SOURCE_FILL_UNVERIFIED",
        "shares":possible,
        "buy_cash_ntd":outlay,
        "unused_principal_ntd":principal-outlay,
        "has_odd_lot":bool(possible%1000),
        "exact_e3_split_feasible":bool(possible>=4 and possible%4==0),
    }


def e3_sell_shares(original_shares:int,num_fills:int)->tuple[int,...]:
    """One stop before target, first25+remaining75 stop, or 25/25/50.

    Does not decide whether a target was reached; prices/order come from
    an independent as-of-T replay with conservative OHLC event ordering.
    """
    if not isinstance(original_shares,int) or original_shares<4 or original_shares%4:
        raise ValueError("E3 needs at least four shares, divisible by four")
    q=original_shares//4
    if num_fills==1:return (original_shares,)
    if num_fills==2:return (q,3*q)
    if num_fills==3:return (q,q,2*q)
    raise ValueError("E3 requires one, two or three verified sell fills")


def e3_remaining_75_breakeven_price(entry_price:float,original_shares:int,
                                   costs:TaiwanCostAssumption,
                                   *,tick:float=.01)->float:
    """Price to stop remaining 75% after first25 sale, including its OWN costs.

    It DOES NOT use the first 25% profit to subsidize remaining-share basis.
    First sold quarter's entry commission allocated pro-rata; remaining
    basis = 75% entry notional + 75% original BUY fee.
    This is a next-session protective STOP REFERENCE only, not a guaranteed
    fill; a gap may execute below its price. Tick is a parameter, not
    proof of the venue's historical price-limit/tick ladder.
    """
    p=_valid_price(entry_price)
    costs.validate()
    q1,remaining=e3_sell_shares(original_shares,2)
    tick=_valid_price(tick)
    initial_buy_fee=costs.commission(p*original_shares)
    remaining_basis=remaining*p+(remaining/original_shares)*initial_buy_fee
    low=p
    high=p*1.1
    for _ in range(20):
        if costs.sell_cash(remaining,high)>=remaining_basis:break
        high*=1.5
    else:raise ValueError("Unable to find fee-inclusive breakeven")
    for _ in range(70):
        mid=(low+high)/2
        if costs.sell_cash(remaining,mid)>=remaining_basis:high=mid
        else:low=mid
    rounded=math.ceil((high-1e-11)/tick)*tick
    while costs.sell_cash(remaining,rounded)+1e-6<remaining_basis:
        rounded+=tick
    return round(rounded,8)


def realized_fixed_principal_trade(*,mode:str,entry_price:float,
                                   initial_structure_stop:float,
                                   fixed_principal_ntd:float,
                                   sell_fill_prices:Sequence[float],
                                   costs:TaiwanCostAssumption,
                                   allow_full_e3_exit_before_target:bool=True)->dict:
    """Result when all units have actually been assigned to simulated exit fills.

    Different R0 distances weight percent/NTD outcomes DIFFERENTLY. No
    closed-trade result is produced for absent/partially observed fills.
    """
    if mode not in ALL_EXIT_IDS:raise ValueError("Unknown E0..E4 exit mode")
    entry=_valid_price(entry_price)
    stop=_valid_price(initial_structure_stop)
    if stop>=entry:raise ValueError("Structural R0 per share must be positive")
    if not sell_fill_prices:
        return {"status":"RIGHT_CENSORED_OR_EXIT_FILLS_MISSING",
                "realized_net_R":None,"net_return_pct":None,
                "net_profit_ntd":None}
    prices=[_valid_price(p) for p in sell_fill_prices]
    e3=mode.startswith("E3_")
    allocation=affordable_shares(fixed_principal_ntd,entry,costs,
                                 e3_exact_quarters=e3)
    if allocation["shares"]==0:
        return {**allocation,"realized_net_R":None,
                "net_return_pct":None,"net_profit_ntd":None}
    shares=allocation["shares"]
    if e3:
        if len(prices)==1 and not allow_full_e3_exit_before_target:
            raise ValueError("E3 cannot infer whether first target ever hit")
        exit_shares=e3_sell_shares(shares,len(prices))
    elif len(prices)==1:
        exit_shares=(shares,)
    else:
        raise ValueError("Non-E3 exit must use one aggregated fill; cannot invent stages")
    proceeds=sum(costs.sell_cash(n,p) for n,p in zip(exit_shares,prices))
    pnl=proceeds-allocation["buy_cash_ntd"]
    risk_ntd=shares*(entry-stop)
    weighted_exit_price=sum(n*p for n,p in zip(exit_shares,prices))/shares
    out={
        **allocation,
        "mode":mode,
        "status":STUDY_STATUS,
        "initial_R0_per_share_ntd":entry-stop,
        "initial_risk_full_position_ntd_NOT_FIXED":risk_ntd,
        "exit_shares":exit_shares,
        "exit_prices":tuple(prices),
        "sell_orders":len(prices),
        "weighted_gross_exit_price":weighted_exit_price,
        "gross_profit_ntd":sum(n*(p-entry) for n,p in zip(exit_shares,prices)),
        "net_profit_ntd":pnl,
        "net_return_pct":100*pnl/allocation["buy_cash_ntd"],
        "realized_net_R":pnl/risk_ntd,
        "principal_recovered_cash_ntd":proceeds,
        "fractional_shares_ever_used":False,
        "max_capital_exposure_fraction":1.0,
        "cost_assumptions_not_broker_verified":True,
        "source_trade_fills_rights_PIT_not_verified":True,
    }
    if e3 and len(prices)>=2:
        out["remaining_75_stop_breakeven_reference_before_second_sale"]=(
            e3_remaining_75_breakeven_price(entry,shares,costs))
        if len(prices)==2:
            out["remaining_stop_gap_below_breakeven_reference"]=(
                prices[1] < out["remaining_75_stop_breakeven_reference_before_second_sale"])
    return out


def portfolio_slot_feasibility(*,starting_cash_ntd:float,
                               max_positions:int,entry_prices:Sequence[float],
                               costs:TaiwanCostAssumption,
                               e3_exact_quarters:bool=False)->dict:
    """Sizing diagnostic only. Up to 100% cash incl buy costs; not 80%, no loan.

    Scenario limits 3/5/8/10 are comparative, not a user's fixed lot choice.
    """
    if max_positions not in (3,5,8,10):
        raise ValueError("Supported portfolio capacity scenarios: 3/5/8/10")
    capital=float(starting_cash_ntd)
    if not math.isfinite(capital) or capital<=0:
        raise ValueError("Invalid capital")
    slot=capital/max_positions
    if len(entry_prices)>max_positions:
        raise ValueError("More proposed positions than slot cap")
    rows=[affordable_shares(slot,p,costs,e3_exact_quarters=e3_exact_quarters)
          for p in entry_prices]
    spent=sum(x["buy_cash_ntd"] for x in rows)
    if spent>capital+1e-7:raise AssertionError("Cannot spend more than 100%")
    return {
        "starting_cash_ntd":capital,"max_exposure_fraction":1.0,
        "max_positions_scenario":max_positions,"equal_nominal_slot_ntd":slot,
        "spent_including_buy_fees_ntd":spent,
        "cash_remaining_ntd":capital-spent,
        "uninvestable_position_count":sum(x["shares"]==0 for x in rows),
        "buyable_shares_each":tuple(x["shares"] for x in rows),
        "no_fixed_ntd_risk_sizing":True,
        "not_a_verified_portfolio_equity_curve":True,
    }
