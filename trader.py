import json
from typing import Dict, List, Tuple
from prosperity4bt.datamodel import Order, OrderDepth, Symbol, TradingState


class Trader:
    """
    Two separate strategies exploiting each product's specific statistical pattern:

    INTARIAN_PEPPER_ROOT (IPR):
    - Pattern: Pure linear uptrend (+0.1 per tick), ACF of diffs = -0.5
    - Strategy: Get max long ASAP, never sell. Trend dominates all other signals.
    - Limit-safe: track original_pos to prevent passive sell from violating exchange limit.

    ASH_COATED_OSMIUM (ACO):
    - Pattern: Mean-reverting around ~10000, ACF of diffs = -0.5 (strong reversal signal)
    - Strategy: Slow EMA (alpha=0.9) for stable fair value + ACF-based predictive taking
      threshold. After price drops, take asks at fair too (expecting reversion up).
      After price rises, take bids at fair too (expecting reversion down).
    - Wide passive spread (±6) captures mean reversion at extremes efficiently.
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
        """
        IPR Strategy: Pure trend following.
        Pattern: Linear uptrend +0.1/tick. Get max long in first few ticks, hold forever.
        Key fix: passive_sell uses original_pos (pre-loop), avoiding exchange limit violation.
        """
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

        original_pos = position  # save BEFORE active trades (prevents limit violation)

        # Take ALL available asks — trend makes even "expensive" buys profitable quickly
        for ask_price in sorted(od.sell_orders.keys()):
            qty = min(-od.sell_orders[ask_price], limit - position)
            if qty > 0:
                orders.append(Order(product, ask_price, qty))
                position += qty

        # Only sell at extreme premium — never fight the trend
        for bid_price in sorted(od.buy_orders.keys(), reverse=True):
            if bid_price >= fair + 20:
                qty = min(od.buy_orders[bid_price], limit + position)
                if qty > 0:
                    orders.append(Order(product, bid_price, -qty))
                    position -= qty

        can_buy = limit - position
        # passive_sell capped at limit+original_pos so total_short never exceeds limit
        passive_sell = limit + original_pos

        if can_buy > 0:
            orders.append(Order(product, fair - 1, can_buy))
        if passive_sell > 0:
            orders.append(Order(product, fair + 20, -passive_sell))

        return orders

    def trade_aco(self, od: OrderDepth, position: int, limit: int, td: dict) -> List[Order]:
        """
        ACO Strategy: Mean reversion with predictive taking.
        Pattern: Stationary around 10000, ACF(diffs, lag=1) = -0.5 (strong reversal).
        - Slow EMA (alpha=0.9) for stable long-run fair value anchor
        - Predictive take threshold: after price drops, also take asks AT fair (expecting rise)
          After price rises, also take bids AT fair (expecting fall). Factor = 0.1 * ACF.
        - Wide passive spread ±6 captures extreme deviations efficiently.
        """
        orders: List[Order] = []
        product = "ASH_COATED_OSMIUM"

        best_bid = max(od.buy_orders.keys()) if od.buy_orders else None
        best_ask = min(od.sell_orders.keys()) if od.sell_orders else None
        if best_bid is None and best_ask is None:
            return orders

        mid = (best_bid + best_ask) / 2 if best_bid and best_ask else (best_bid or best_ask)

        # Slow EMA (alpha=0.9): more stable fair value, less noise from short-term moves
        ema = td.get("aco_ema", mid)
        ema = ema * 0.9 + mid * 0.1
        td["aco_ema"] = ema
        fair = round(ema)

        # Predictive taking using ACF=-0.5: shift take threshold by predicted next move
        # If price just dropped: ft > fair → also take asks AT fair (buy more aggressively)
        # If price just rose:   ft < fair → also take bids AT fair (sell more aggressively)
        prev_mid = td.get("aco_prev", mid)
        last_change = mid - prev_mid
        td["aco_prev"] = mid
        ft = fair + 0.1 * (-0.5) * last_change  # small shift, float for edge cases at fair

        original_pos = position
        active_long = 0
        active_short = 0

        # Take mispriced orders vs predictive threshold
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

        # Passive spread ±6: captures mean reversion when price deviates significantly
        # Cap passive orders to never violate exchange limit (uses original_pos)
        passive_buy = (limit - original_pos) - active_long
        passive_sell = (limit + original_pos) - active_short
        half_spread = 6

        if passive_buy > 0:
            orders.append(Order(product, fair - half_spread, passive_buy))
        if passive_sell > 0:
            orders.append(Order(product, fair + half_spread, -passive_sell))

        return orders
