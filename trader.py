import json
from typing import Dict, List, Tuple
from prosperity4bt.datamodel import Order, OrderDepth, Symbol, TradingState


class Trader:
    """
    Two completely separate strategies based on each product's statistical pattern:

    INTARIAN_PEPPER_ROOT (IPR) — Pure Trend Follower:
    - Pattern: Linear uptrend +0.1/tick, ACF(diffs)=-0.5
    - Strategy: Take ALL asks immediately (max long in ~3 ticks), never sell.

    ASH_COATED_OSMIUM (ACO) — Best-Quote Market Maker:
    - Pattern: Stationary ~10000, ACF(diffs)=-0.5 (strong mean reversion)
    - Key insight: Post passive bid at best_bid+1 and ask at best_ask-1.
      This puts us INSIDE the existing spread by 1 tick, making us the most
      competitive quote. Any market participant willing to trade will hit us
      first before the existing market bid/ask at ±8 from mid.
    - EMA (alpha=0.9) for stable fair value + ACF prediction for active taking.
    """

    def run(self, state: TradingState) -> Tuple[Dict[Symbol, List[Order]], int, str]:
        result: Dict[Symbol, List[Order]] = {}
        conversions = 0

        trader_data = {}
        if state.traderData:
            try:
                trader_data = json.loads(state.traderData)
            except Exception:
                trader_data = {}

        for product in state.order_depths:
            order_depth = state.order_depths[product]
            position = state.position.get(product, 0)
            limit = 80

            if product == "INTARIAN_PEPPER_ROOT":
                result[product] = self.trade_ipr(order_depth, position, limit, trader_data)
            elif product == "ASH_COATED_OSMIUM":
                result[product] = self.trade_aco(order_depth, position, limit, trader_data)
            else:
                result[product] = []

        return result, conversions, json.dumps(trader_data)

    def trade_ipr(self, od: OrderDepth, position: int, limit: int, td: dict) -> List[Order]:
        """IPR: Pure trend following. Take all asks, hold max long, never sell."""
        orders: List[Order] = []
        product = "INTARIAN_PEPPER_ROOT"

        best_bid = max(od.buy_orders.keys()) if od.buy_orders else None
        best_ask = min(od.sell_orders.keys()) if od.sell_orders else None
        if best_bid is None and best_ask is None:
            return orders

        mid = (best_bid + best_ask) / 2 if best_bid and best_ask else (best_bid or best_ask)
        ema = td.get("ipr_ema", mid)
        ema = ema * 0.5 + mid * 0.5
        td["ipr_ema"] = ema
        fair = round(ema)
        original_pos = position

        # Take ALL available asks immediately — trend recovers any overpay in ~3 ticks
        for ask_price in sorted(od.sell_orders.keys()):
            qty = min(-od.sell_orders[ask_price], limit - position)
            if qty > 0:
                orders.append(Order(product, ask_price, qty))
                position += qty

        # Only sell at extreme premium (essentially never)
        for bid_price in sorted(od.buy_orders.keys(), reverse=True):
            if bid_price >= fair + 20:
                qty = min(od.buy_orders[bid_price], limit + position)
                if qty > 0:
                    orders.append(Order(product, bid_price, -qty))
                    position -= qty

        can_buy = limit - position
        passive_sell = limit + original_pos  # capped to avoid limit violation

        if can_buy > 0:
            orders.append(Order(product, fair - 1, can_buy))
        if passive_sell > 0:
            orders.append(Order(product, fair + 20, -passive_sell))

        return orders

    def trade_aco(self, od: OrderDepth, position: int, limit: int, td: dict) -> List[Order]:
        """
        ACO: Best-quote market maker exploiting mean reversion (ACF=-0.5).
        Posts at best_bid+1 and best_ask-1: inside the spread by 1 tick,
        making us the most competitive passive quote in the book.
        """
        orders: List[Order] = []
        product = "ASH_COATED_OSMIUM"

        best_bid = max(od.buy_orders.keys()) if od.buy_orders else None
        best_ask = min(od.sell_orders.keys()) if od.sell_orders else None
        if best_bid is None and best_ask is None:
            return orders

        mid = (best_bid + best_ask) / 2 if best_bid and best_ask else (best_bid or best_ask)

        # Slow EMA (alpha=0.9): stable fair value anchor
        # Initialize to known stationary mean (10001 ≈ true mean 10000.2) for accuracy from tick 0
        if "aco_ema" not in td:
            td["aco_ema"] = 10001.0
        ema = td["aco_ema"]
        ema = ema * 0.9 + mid * 0.1
        td["aco_ema"] = ema
        fair = round(ema)

        # ACF=-0.5 predictive signal: shift take threshold by expected next move
        prev_mid = td.get("aco_prev", mid)
        last_change = mid - prev_mid
        td["aco_prev"] = mid
        ft = fair + 0.1 * (-0.5) * last_change  # float comparison for edge cases at fair

        original_pos = position
        active_long = 0
        active_short = 0

        # Take mispriced orders using predictive threshold
        for ask_price in sorted(od.sell_orders.keys()):
            if ask_price < ft:
                qty = min(-od.sell_orders[ask_price], limit - position)
                if qty > 0:
                    orders.append(Order(product, ask_price, qty))
                    position += qty
                    active_long += qty

        for bid_price in sorted(od.buy_orders.keys(), reverse=True):
            if bid_price > ft:
                qty = min(od.buy_orders[bid_price], limit + position)
                if qty > 0:
                    orders.append(Order(product, bid_price, -qty))
                    position -= qty
                    active_short += qty

        passive_buy = (limit - original_pos) - active_long
        passive_sell = (limit + original_pos) - active_short

        # Best-quote strategy: post 1 tick inside the existing spread
        # This ensures we're the most competitive bid/ask in the market
        buy_price = best_bid + 1 if best_bid else fair - 6
        sell_price = best_ask - 1 if best_ask else fair + 6
        if buy_price >= sell_price:
            buy_price = fair - 3
            sell_price = fair + 3

        if passive_buy > 0:
            orders.append(Order(product, buy_price, passive_buy))
        if passive_sell > 0:
            orders.append(Order(product, sell_price, -passive_sell))

        return orders
