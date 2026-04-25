import json
import math
from typing import Dict, List, Tuple

try:
    from datamodel import Order, OrderDepth, TradingState
except ImportError:
    class Order:
        def __init__(self, symbol: str, price: int, quantity: int) -> None:
            self.symbol = symbol
            self.price = price
            self.quantity = quantity

        def __repr__(self) -> str:
            return f"Order({self.symbol}, {self.price}, {self.quantity})"

    class OrderDepth:
        def __init__(self) -> None:
            self.buy_orders: Dict[int, int] = {}
            self.sell_orders: Dict[int, int] = {}

    class TradingState:
        pass


class Trader:
    HYDROGEL = "HYDROGEL_PACK"
    VELVET = "VELVETFRUIT_EXTRACT"
    VOUCHERS = {
        "VEV_4000": 4000,
        "VEV_4500": 4500,
        "VEV_5000": 5000,
        "VEV_5100": 5100,
        "VEV_5200": 5200,
        "VEV_5300": 5300,
        "VEV_5400": 5400,
        "VEV_5500": 5500,
        "VEV_6000": 6000,
        "VEV_6500": 6500,
    }
    LIMITS = {
        HYDROGEL: 200,
        VELVET: 200,
        **{voucher: 300 for voucher in VOUCHERS},
    }
    ACTIVE_VOUCHERS = {"VEV_4000", "VEV_4500", "VEV_5000", "VEV_5100", "VEV_5200", "VEV_5300", "VEV_5400", "VEV_6000", "VEV_6500"}
    VOUCHER_TRADE_CAP = 400
    FLATTEN_AFTER_TIMESTAMP = 64_700

    HYDROGEL_FAIR = 9954
    HYDROGEL_LIMIT = 200
    HYDROGEL_ENABLED = True

    # Historical fit from days 0, 1 and 2:
    # implied_vol ~= a + b*m + c*m^2, where m = ln(K / S) / sqrt(T).
    # This keeps the day-3 bot adaptive to the current underlying level.
    VOL_A = 0.23074744
    VOL_B = 0.002
    VOL_C = 0.0235

    # Edge floors: lowered for active OTM strikes to capture more fills.
    # Market edge at competition start is ~$17/$11/$5.7 for 5300/5400/5500,
    # so even at floor=1.5 the bot only trades when clearly mispriced.
    OPTION_EDGE_FLOOR = {
        "VEV_4000": 0.5,
        "VEV_4500": 0.5,
        "VEV_5000": 2.8,
        "VEV_5100": 2.0,
        "VEV_5200": 2.8,
        "VEV_5300": 2.8,
        "VEV_5400": 2.8,
        "VEV_5500": 3.0,
        "VEV_6000": 0.5,
        "VEV_6500": 1.0,
    }

    def run(self, state: TradingState):
        result: Dict[str, List[Order]] = {}
        projected_positions = dict(getattr(state, "position", {}) or {})

        # Hydrogel re-enabled with tight limit=30
        projected_positions[self.HYDROGEL] = projected_positions.get(self.HYDROGEL, 0)
        if self.HYDROGEL_ENABLED:
            hydrogel_orders = self.trade_hydrogel(state, projected_positions)
            if hydrogel_orders:
                result[self.HYDROGEL] = hydrogel_orders

        velvet_mid = self.mid_price(state.order_depths.get(self.VELVET))
        option_deltas: Dict[str, float] = {}
        if velvet_mid is not None:
            if getattr(state, "timestamp", 0) >= self.FLATTEN_AFTER_TIMESTAMP:
                flatten_orders = self.flatten_active_vouchers(state, projected_positions)
                if flatten_orders:
                    result.update(flatten_orders)
                trader_data = json.dumps({"strategy": "r3_voucher_timed_flatten"})
                return result, 0, trader_data

            for symbol, strike in self.VOUCHERS.items():
                if symbol not in self.ACTIVE_VOUCHERS:
                    continue
                depth = state.order_depths.get(symbol)
                if depth is None:
                    continue
                orders, delta = self.trade_voucher(
                    state, projected_positions, symbol, strike, velvet_mid, depth
                )
                option_deltas[symbol] = delta
                if orders:
                    result[symbol] = orders

            hedge_orders = self.hedge_velvet_delta(
                state, projected_positions, velvet_mid, option_deltas
            )
            if hedge_orders:
                result[self.VELVET] = result.get(self.VELVET, []) + hedge_orders

        trader_data = json.dumps({"strategy": "r3_voucher_timed_flatten"})
        return result, 0, trader_data

    def flatten_active_vouchers(
        self, state: TradingState, projected_positions: Dict[str, int]
    ) -> Dict[str, List[Order]]:
        result: Dict[str, List[Order]] = {}
        for symbol in self.ACTIVE_VOUCHERS:
            depth = state.order_depths.get(symbol)
            pos = projected_positions.get(symbol, 0)
            if depth is None or pos == 0:
                continue

            orders: List[Order] = []
            if pos < 0:
                remaining = -pos
                for ask, volume in sorted(depth.sell_orders.items()):
                    qty = min(remaining, -volume)
                    if qty <= 0:
                        continue
                    orders.append(Order(symbol, ask, qty))
                    remaining -= qty
                    projected_positions[symbol] += qty
                    if remaining <= 0:
                        break
            else:
                remaining = pos
                for bid, volume in sorted(depth.buy_orders.items(), reverse=True):
                    qty = min(remaining, volume)
                    if qty <= 0:
                        continue
                    orders.append(Order(symbol, bid, -qty))
                    remaining -= qty
                    projected_positions[symbol] -= qty
                    if remaining <= 0:
                        break

            if orders:
                result[symbol] = orders
        return result

    def trade_hydrogel_tight(
        self, state, projected_positions
    ):
        symbol = self.HYDROGEL
        depth = state.order_depths.get(symbol)
        if depth is None:
            return []

        orders = []
        fair = self.HYDROGEL_FAIR
        pos = projected_positions.get(symbol, 0)
        limit = self.HYDROGEL_LIMIT

        # Aggressive fills only when very mispriced
        for ask, volume in sorted(depth.sell_orders.items()):
            if ask > fair - 5:
                break
            qty = min(-volume, limit - pos)
            if qty <= 0:
                break
            orders.append(Order(symbol, ask, qty))
            pos += qty

        if pos == projected_positions.get(symbol, 0):
            for bid, volume in sorted(depth.buy_orders.items(), reverse=True):
                if bid < fair + 17:
                    break
                qty = min(volume, limit + pos)
                if qty <= 0:
                    break
                orders.append(Order(symbol, bid, -qty))
                pos -= qty

        # Small passive quotes size=3
        buy_ordered = sum(o.quantity for o in orders if o.quantity > 0)
        sell_ordered = -sum(o.quantity for o in orders if o.quantity < 0)
        start_pos = projected_positions.get(symbol, 0)
        if start_pos + buy_ordered < limit:
            orders.append(Order(symbol, fair, min(5, limit - start_pos - buy_ordered)))
        if start_pos - sell_ordered > -limit:
            orders.append(Order(symbol, fair, -min(5, limit + start_pos - sell_ordered)))

        projected_positions[symbol] = pos
        return orders

    def trade_hydrogel(
        self, state: TradingState, projected_positions: Dict[str, int]
    ) -> List[Order]:
        if getattr(state, "timestamp", 0) < 16200:
            return []
        symbol = self.HYDROGEL
        depth = state.order_depths.get(symbol)
        if depth is None:
            return []

        orders: List[Order] = []
        fair = self.HYDROGEL_FAIR
        start_pos = projected_positions.get(symbol, 0)
        pos = start_pos
        limit = self.LIMITS[symbol]

        for ask, volume in sorted(depth.sell_orders.items()):
            if ask > fair - 5:
                break
            qty = min(-volume, limit - pos)
            if qty <= 0:
                break
            orders.append(Order(symbol, ask, qty))
            pos += qty

        if pos == start_pos:
            for bid, volume in sorted(depth.buy_orders.items(), reverse=True):
                if bid < fair + 17:
                    break
                qty = min(volume, limit + pos)
                if qty <= 0:
                    break
                orders.append(Order(symbol, bid, -qty))
                pos -= qty

        # Small passive inventory-reducing quotes around the long-run value.
        buy_ordered = sum(order.quantity for order in orders if order.quantity > 0)
        sell_ordered = -sum(order.quantity for order in orders if order.quantity < 0)
        if start_pos + buy_ordered < limit:
            bid = fair - 8
            qty = min(10, limit - start_pos - buy_ordered)
            orders.append(Order(symbol, bid, qty))
        if start_pos - sell_ordered > -limit:
            ask = fair + 20
            qty = min(14, limit + start_pos - sell_ordered)
            orders.append(Order(symbol, ask, -qty))

        projected_positions[symbol] = pos
        return orders

    def trade_voucher(
        self,
        state: TradingState,
        projected_positions: Dict[str, int],
        symbol: str,
        strike: int,
        velvet_mid: float,
        depth: OrderDepth,
    ) -> Tuple[List[Order], float]:
        orders: List[Order] = []
        t = self.time_to_expiry_years(getattr(state, "timestamp", 0))
        vol = self.smile_vol(velvet_mid, strike, t)
        fair = self.black_scholes_call(velvet_mid, strike, t, vol)
        delta = self.black_scholes_delta(velvet_mid, strike, t, vol)

        start_pos = projected_positions.get(symbol, 0)
        pos = start_pos
        limit = min(self.LIMITS[symbol], self.VOUCHER_TRADE_CAP)
        spread = self.best_spread(depth)
        edge = max(
            self.OPTION_EDGE_FLOOR.get(symbol, 2.0),
            0.45 * spread,
            0.001 * max(fair, 1.0),
        )

        for ask, volume in sorted(depth.sell_orders.items()):
            if ask > fair - edge:
                break
            qty = min(-volume, limit - pos)
            if qty <= 0:
                break
            orders.append(Order(symbol, ask, qty))
            pos += qty

        threshold = fair + edge
        # Best bid NOT consumed by aggressive fills (those below threshold).
        remaining_best_bid = max(
            (b for b in depth.buy_orders if b < threshold),
            default=0,
        )

        if pos == start_pos:
            for bid, volume in sorted(depth.buy_orders.items(), reverse=True):
                if bid < threshold:
                    break
                qty = min(volume, limit + pos)
                if qty <= 0:
                    break
                orders.append(Order(symbol, bid, -qty))
                pos -= qty

        if fair > 2.0:
            inventory_skew = 0.4 * (start_pos / limit) * edge
            quote_fair = fair - inventory_skew
            bid_quote = max(0, int(math.floor(quote_fair - edge)))
            ask_quote = max(1, int(math.ceil(quote_fair + edge)))
            # Clamp passive sell to at least the best remaining bid so we don't
            # get filled at our limit when the market is bidding higher.
            if remaining_best_bid > ask_quote:
                ask_quote = remaining_best_bid
            if bid_quote < ask_quote:
                buy_ordered = sum(order.quantity for order in orders if order.quantity > 0)
                sell_ordered = -sum(order.quantity for order in orders if order.quantity < 0)
                if start_pos + buy_ordered < limit:
                    quote_qty = min(60, limit - start_pos - buy_ordered)
                    orders.append(Order(symbol, bid_quote, quote_qty))
                if start_pos - sell_ordered > -limit:
                    quote_qty = min(60, limit + start_pos - sell_ordered)
                    orders.append(Order(symbol, ask_quote, -quote_qty))

        projected_positions[symbol] = pos
        return orders, delta

    def hedge_velvet_delta(
        self,
        state: TradingState,
        projected_positions: Dict[str, int],
        velvet_mid: float,
        option_deltas: Dict[str, float],
    ) -> List[Order]:
        # Live logs show the selected voucher shorts were profitable, while
        # the delta hedge consumed more PnL than it protected. Keep the book
        # simple and avoid directional Velvetfruit inventory for this variant.
        return []

        depth = state.order_depths.get(self.VELVET)
        if depth is None:
            return []

        option_delta = 0.0
        for symbol, delta in option_deltas.items():
            option_delta += projected_positions.get(symbol, 0) * delta

        velvet_pos = projected_positions.get(self.VELVET, 0)
        target_pos = int(round(-option_delta))
        target_pos = max(-self.LIMITS[self.VELVET], min(self.LIMITS[self.VELVET], target_pos))
        need = target_pos - velvet_pos

        if abs(need) < 12:
            return []

        orders: List[Order] = []
        pos = velvet_pos
        if need > 0:
            max_buy = min(need, self.LIMITS[self.VELVET] - pos)
            for ask, volume in sorted(depth.sell_orders.items()):
                if ask > velvet_mid + 3:
                    break
                qty = min(-volume, max_buy)
                if qty <= 0:
                    break
                orders.append(Order(self.VELVET, ask, qty))
                pos += qty
                max_buy -= qty
                if max_buy <= 0:
                    break
        else:
            max_sell = min(-need, self.LIMITS[self.VELVET] + pos)
            for bid, volume in sorted(depth.buy_orders.items(), reverse=True):
                if bid < velvet_mid - 3:
                    break
                qty = min(volume, max_sell)
                if qty <= 0:
                    break
                orders.append(Order(self.VELVET, bid, -qty))
                pos -= qty
                max_sell -= qty
                if max_sell <= 0:
                    break

        projected_positions[self.VELVET] = pos
        return orders

    def time_to_expiry_years(self, timestamp: int) -> float:
        # Round 3 starts with TTE=5 days. One full trading day spans ~1,000,000.
        day_fraction = max(0.0, min(1.0, timestamp / 1_000_000))
        return max(1.0 / 365.0, (5.0 - day_fraction) / 365.0)

    def smile_vol(self, spot: float, strike: int, t: float) -> float:
        moneyness = math.log(strike / spot) / math.sqrt(max(t, 1e-9))
        vol = self.VOL_A + self.VOL_B * moneyness + self.VOL_C * moneyness * moneyness
        return max(0.05, min(1.25, vol))

    def black_scholes_call(self, spot: float, strike: int, t: float, vol: float) -> float:
        if t <= 0 or vol <= 0:
            return max(0.0, spot - strike)
        sqrt_t = math.sqrt(t)
        d1 = (math.log(spot / strike) + 0.5 * vol * vol * t) / (vol * sqrt_t)
        d2 = d1 - vol * sqrt_t
        return spot * self.norm_cdf(d1) - strike * self.norm_cdf(d2)

    def black_scholes_delta(self, spot: float, strike: int, t: float, vol: float) -> float:
        if t <= 0 or vol <= 0:
            return 1.0 if spot > strike else 0.0
        d1 = (math.log(spot / strike) + 0.5 * vol * vol * t) / (vol * math.sqrt(t))
        return self.norm_cdf(d1)

    def norm_cdf(self, value: float) -> float:
        return 0.5 * (1.0 + math.erf(value / math.sqrt(2.0)))

    def mid_price(self, depth: OrderDepth) -> float:
        if depth is None or not depth.buy_orders or not depth.sell_orders:
            return None
        return (max(depth.buy_orders) + min(depth.sell_orders)) / 2.0

    def best_spread(self, depth: OrderDepth) -> float:
        if not depth.buy_orders or not depth.sell_orders:
            return 1.0
        return max(1.0, min(depth.sell_orders) - max(depth.buy_orders))
