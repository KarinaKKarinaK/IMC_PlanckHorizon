import json
from typing import Dict, List, Tuple
from datamodel import Order, OrderDepth, Symbol, TradingState


class Trader:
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
        """IPR has a strong linear uptrend. Take all asks to build max long ASAP, never sell."""
        orders: List[Order] = []
        product = "INTARIAN_PEPPER_ROOT"

        best_bid = max(od.buy_orders.keys()) if od.buy_orders else None
        best_ask = min(od.sell_orders.keys()) if od.sell_orders else None

        if best_bid is None and best_ask is None:
            return orders

        if best_bid is not None and best_ask is not None:
            mid = (best_bid + best_ask) / 2
        elif best_bid is not None:
            mid = best_bid
        else:
            mid = best_ask

        ema_key = "ipr_ema"
        if ema_key in td:
            ema = td[ema_key] * 0.5 + mid * 0.5
        else:
            ema = mid
        td[ema_key] = ema

        fair = round(ema)
        original_pos = position  # save before active trades

        # Take ALL available asks to reach max long immediately
        if od.sell_orders:
            for ask_price in sorted(od.sell_orders.keys()):
                ask_vol = -od.sell_orders[ask_price]
                can_buy = limit - position
                qty = min(ask_vol, can_buy)
                if qty > 0:
                    orders.append(Order(product, ask_price, qty))
                    position += qty

        # Only sell at extreme premium — never fight the uptrend
        if od.buy_orders:
            for bid_price in sorted(od.buy_orders.keys(), reverse=True):
                if bid_price >= fair + 20:
                    bid_vol = od.buy_orders[bid_price]
                    can_sell = limit + position
                    qty = min(bid_vol, can_sell)
                    if qty > 0:
                        orders.append(Order(product, bid_price, -qty))
                        position -= qty

        can_buy = limit - position
        # KEY FIX: use original_pos for passive sell to avoid limit violation
        passive_sell_cap = limit + original_pos

        if can_buy > 0:
            orders.append(Order(product, fair - 1, can_buy))
        if passive_sell_cap > 0:
            orders.append(Order(product, fair + 20, -passive_sell_cap))

        return orders

    def trade_aco(self, od: OrderDepth, position: int, limit: int, td: dict) -> List[Order]:
        """ACO mean-reverts around ~10000, std~5. Wide passive spread captures mean reversion."""
        orders: List[Order] = []
        product = "ASH_COATED_OSMIUM"

        best_bid = max(od.buy_orders.keys()) if od.buy_orders else None
        best_ask = min(od.sell_orders.keys()) if od.sell_orders else None

        if best_bid is None and best_ask is None:
            return orders

        if best_bid is not None and best_ask is not None:
            mid = (best_bid + best_ask) / 2
        elif best_bid is not None:
            mid = best_bid
        else:
            mid = best_ask

        # Slow EMA as stable anchor for fair value
        ema_key = "aco_ema"
        if ema_key in td:
            ema = td[ema_key] * 0.8 + mid * 0.2
        else:
            ema = mid
        td[ema_key] = ema

        fair = round(ema)
        original_pos = position  # save before active trades
        active_long = 0
        active_short = 0

        # Take immediately mispriced orders
        if od.sell_orders:
            for ask_price in sorted(od.sell_orders.keys()):
                if ask_price < fair:
                    ask_vol = -od.sell_orders[ask_price]
                    can_buy = limit - position
                    qty = min(ask_vol, can_buy)
                    if qty > 0:
                        orders.append(Order(product, ask_price, qty))
                        position += qty
                        active_long += qty

        if od.buy_orders:
            for bid_price in sorted(od.buy_orders.keys(), reverse=True):
                if bid_price > fair:
                    bid_vol = od.buy_orders[bid_price]
                    can_sell = limit + position
                    qty = min(bid_vol, can_sell)
                    if qty > 0:
                        orders.append(Order(product, bid_price, -qty))
                        position -= qty
                        active_short += qty

        # KEY FIX: cap passive orders so total doesn't violate exchange limit
        passive_buy_cap = (limit - original_pos) - active_long
        passive_sell_cap = (limit + original_pos) - active_short

        half_spread = 6

        if passive_buy_cap > 0:
            orders.append(Order(product, fair - half_spread, passive_buy_cap))
        if passive_sell_cap > 0:
            orders.append(Order(product, fair + half_spread, -passive_sell_cap))

        return orders
