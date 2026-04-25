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
    ACTIVE_VOUCHERS = {"VEV_4000", "VEV_4500", "VEV_5100", "VEV_5200", "VEV_5300", "VEV_5400", "VEV_6000", "VEV_6500"}
    VOUCHER_TRADE_CAP = 400
    FLATTEN_AFTER_TIMESTAMP = 64_700

    HYDROGEL_FAIR = 9955
    HYDROGEL_LIMIT = 200
    HYDROGEL_ENABLED = True

    # Historical fit from days 0, 1 and 2:
    # implied_vol ~= a + b*m + c*m^2, where m = ln(K / S) / sqrt(T).
    # This keeps the day-3 bot adaptive to the current underlying level.
    VOL_A = 0.23074744
    VOL_B = 0.002
    VOL_C = 0.024

    # Edge floors: lowered for active OTM strikes to capture more fills.
    # Market edge at competition start is ~$17/$11/$5.7 for 5300/5400/5500,
    # so even at floor=1.5 the bot only trades when clearly mispriced.
    OPTION_EDGE_FLOOR = {
        "VEV_4000": 0.5,
        "VEV_4500": 0.5,
        "VEV_5000": 2.0,
        "VEV_5100": 2.0,
        "VEV_5200": 2.8,
        "VEV_5300": 2.8,
        "VEV_5400": 2.8,
        "VEV_5500": 4.0,
        "VEV_6000": 0.5,
        "VEV_6500": 1.0,
    }

    def run(self, state: TradingState):
        result: Dict[str, List[Order]] = {}
        projected_positions = dict(getattr(state, "position", {}) or {})

        # Load persistent state for IPR/ACO EMA tracking
        td: dict = {}
        if getattr(state, "traderData", None):
            try:
                td = json.loads(state.traderData)
            except Exception:
                td = {}

        # --- Round 1/2 products ---
        for product in state.order_depths:
            od = state.order_depths[product]
            pos = getattr(state, "position", {}).get(product, 0) if state.position else 0
            if product == "INTARIAN_PEPPER_ROOT":
                result[product] = self.trade_ipr(od, pos, 80, td)
            elif product == "ASH_COATED_OSMIUM":
                result[product] = self.trade_aco(od, pos, 80, td)

        projected_positions[self.HYDROGEL] = projected_positions.get(self.HYDROGEL, 0)

        velvet_mid = self.mid_price(state.order_depths.get(self.VELVET))
        option_deltas: Dict[str, float] = {}
        if velvet_mid is not None:
            if getattr(state, "timestamp", 0) >= self.FLATTEN_AFTER_TIMESTAMP:
                flatten_orders = self.flatten_active_vouchers(state, projected_positions)
                if flatten_orders:
                    result.update(flatten_orders)
                # Hydrogel still runs after voucher flatten
                if self.HYDROGEL_ENABLED:
                    hydrogel_orders = self.trade_hydrogel(state, projected_positions)
                    if hydrogel_orders:
                        result[self.HYDROGEL] = hydrogel_orders
                # VF trend + passive sell continues during flatten
                vf_orders = self.trade_velvet_trend(state, projected_positions, velvet_mid, limit=200)
                if vf_orders:
                    result[self.VELVET] = result.get(self.VELVET, []) + vf_orders
                trader_data = json.dumps({"strategy": "r3_voucher_timed_flatten"})
                return result, 0, trader_data

        # Hydrogel market-making
        if self.HYDROGEL_ENABLED:
            hydrogel_orders = self.trade_hydrogel(state, projected_positions)
            if hydrogel_orders:
                result[self.HYDROGEL] = hydrogel_orders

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

            # Velvetfruit trend-following: take all asks
            vf_orders = self.trade_velvet_trend(state, projected_positions, velvet_mid, limit=200)
            if vf_orders:
                result[self.VELVET] = result.get(self.VELVET, []) + vf_orders


            hedge_orders = self.hedge_velvet_delta(
                state, projected_positions, velvet_mid, option_deltas
            )
            if hedge_orders:
                result[self.VELVET] = result.get(self.VELVET, []) + hedge_orders

        td["strategy"] = "r3_full"
        return result, 0, json.dumps(td)

    def trade_ipr(self, od: OrderDepth, position: int, limit: int, td: dict) -> List[Order]:
        """IPR: Pure trend follower. Take all asks, hold max long."""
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
        for ask_price in sorted(od.sell_orders.keys()):
            if ask_price > fair + 7:  # Cap buys to within 7 of EMA
                break
            qty = min(-od.sell_orders[ask_price], limit - position)
            if qty > 0:
                orders.append(Order(product, ask_price, qty))
                position += qty
        for bid_price in sorted(od.buy_orders.keys(), reverse=True):
            if bid_price >= fair + 40:
                qty = min(od.buy_orders[bid_price], limit + position)
                if qty > 0:
                    orders.append(Order(product, bid_price, -qty))
                    position -= qty
        can_buy = limit - position
        passive_sell = limit + original_pos
        if can_buy > 0:
            orders.append(Order(product, fair - 1, can_buy))
        if passive_sell > 0:
            orders.append(Order(product, fair + 40, -passive_sell))
        return orders

    def trade_aco(self, od: OrderDepth, position: int, limit: int, td: dict) -> List[Order]:
        """ACO: Best-quote market maker exploiting mean reversion (ACF=-0.5).
        Posts 1 tick inside best bid/ask — most competitive passive quote in book."""
        orders: List[Order] = []
        product = "ASH_COATED_OSMIUM"
        best_bid = max(od.buy_orders.keys()) if od.buy_orders else None
        best_ask = min(od.sell_orders.keys()) if od.sell_orders else None
        if best_bid is None and best_ask is None:
            return orders
        mid = (best_bid + best_ask) / 2 if best_bid and best_ask else (best_bid or best_ask)
        if "aco_ema" not in td:
            td["aco_ema"] = 10000.0
        ema = td["aco_ema"]
        ema = ema * 0.90 + mid * 0.10
        td["aco_ema"] = ema
        fair = round(ema)
        prev_mid = td.get("aco_prev", mid)
        last_change = mid - prev_mid
        td["aco_prev"] = mid
        ft = fair + 0.1 * (-0.5) * last_change
        original_pos = position
        active_long = 0
        active_short = 0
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
        # Aggressive mean-reversion when significantly mispriced
        if mid < ema - 10 and best_ask is not None and (limit - position) > 0:
            qty = limit - position
            orders.append(Order(product, best_ask, qty))
            position += qty
            active_long += qty
        elif mid > ema + 10 and best_bid is not None and (limit + position) > 0:
            qty = limit + position
            orders.append(Order(product, best_bid, -qty))
            position -= qty
            active_short += qty
        passive_buy = (limit - original_pos) - active_long
        passive_sell = (limit + original_pos) - active_short
        buy_price = best_bid + 1 if best_bid else fair - 8
        sell_price = best_ask - 1 if best_ask else fair + 8
        if buy_price >= sell_price:
            buy_price = fair - 4
            sell_price = fair + 4
        if passive_buy > 0:
            orders.append(Order(product, buy_price, passive_buy))
        if passive_sell > 0:
            orders.append(Order(product, sell_price, -passive_sell))
        return orders

    def trade_velvet_trend(self, state, projected_positions, mid, limit=200):
        """Velvetfruit trend follower: take asks at or below mid+1. Also swing-trade when at max."""
        if mid is None:
            return []
        depth = state.order_depths.get(self.VELVET)
        if depth is None:
            return []
        orders = []
        pos = projected_positions.get(self.VELVET, 0)
        # Buy when ask <= mid+1
        for ask_price in sorted(depth.sell_orders.keys()):
            if ask_price > mid + 1:
                break
            qty = min(-depth.sell_orders[ask_price], limit - pos)
            if qty > 0:
                orders.append(Order(self.VELVET, ask_price, qty))
                pos += qty
        # Passive sell: post ask at best_ask (mid+3) when we have significant long position
        # This is the main competition lever - NPC bots will fill our ask
        if pos > 10:
            best_ask = min(depth.sell_orders.keys()) if depth.sell_orders else int(mid + 3)
            orders.append(Order(self.VELVET, best_ask, -min(100, pos)))
        projected_positions[self.VELVET] = pos
        return orders

    def trade_velvet_mm(self, state: TradingState, projected_positions: Dict[str, int],
                        mid: float) -> List[Order]:
        """Velvetfruit market-making using LOB micro-price and OBI signal.
        
        From paper 2504.13521v2: use volume imbalance to predict next price direction.
        OBI = (bid_vol - ask_vol) / (bid_vol + ask_vol)
        OBI > 0 → price going UP → lean short (post smaller bid, larger ask)
        OBI < 0 → price going DOWN → lean long (post larger bid, smaller ask)
        Micro-price used as center instead of naive mid-price.
        """
        if mid is None:
            return []
        depth = state.order_depths.get(self.VELVET)
        if depth is None:
            return []
        pos = projected_positions.get(self.VELVET, 0)
        limit = 200
        best_bid = max(depth.buy_orders) if depth.buy_orders else int(mid - 3)
        best_ask = min(depth.sell_orders) if depth.sell_orders else int(mid + 3)
        
        # LOB micro-price (better center than naive mid)
        if depth.buy_orders and depth.sell_orders:
            bv = depth.buy_orders[best_bid]
            av = -depth.sell_orders[best_ask]
            tv = bv + av
            micro = best_bid + (best_ask - best_bid) * bv / tv if tv > 0 else mid
            # OBI signal: positive = buying pressure = price going up
            obi = (bv - av) / tv if tv > 0 else 0.0
        else:
            micro = mid
            obi = 0.0
        
        # Inventory + OBI combined skew
        inv_skew = int((pos / limit) * 2)
        obi_skew = int(obi * 2)  # lean against imbalance (contrarian)
        total_skew = inv_skew + obi_skew
        
        buy_p = best_bid + 1 - total_skew
        sell_p = best_ask - 1 - total_skew
        if buy_p >= sell_p:
            buy_p = int(micro - 1)
            sell_p = int(micro + 1)
        if buy_p >= sell_p:
            return []
        
        orders: List[Order] = []
        if pos < limit:
            orders.append(Order(self.VELVET, buy_p, min(200, limit - pos)))
        if pos > -limit:
            orders.append(Order(self.VELVET, sell_p, -min(200, limit + pos)))
        projected_positions[self.VELVET] = pos
        return orders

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
            if pos < 16200:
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
            if ask > fair - 6:
                break
            qty = min(-volume, limit - pos)
            if qty <= 0:
                break
            orders.append(Order(symbol, ask, qty))
            pos += qty

        if pos == projected_positions.get(symbol, 0):
            for bid, volume in sorted(depth.buy_orders.items(), reverse=True):
                if bid < fair + 55:
                    break
                qty = min(volume, min(50, limit + pos))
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
            if ask > fair - 6:
                break
            qty = min(-volume, limit - pos)
            if qty <= 0:
                break
            orders.append(Order(symbol, ask, qty))
            pos += qty

        if pos == start_pos:
            for bid, volume in sorted(depth.buy_orders.items(), reverse=True):
                if bid < fair + 55:
                    break
                qty = min(volume, min(50, limit + pos))
                if qty <= 0:
                    break
                orders.append(Order(symbol, bid, -qty))
                pos -= qty
        # Moderate aggressive sell: take bids >= fair+19 when long heavy  
        if pos == start_pos and start_pos > 60:
            total_sell_capacity = min(start_pos - 40, 160)  # sell down to pos=40
            for bid, volume in sorted(depth.buy_orders.items(), reverse=True):
                if bid < fair + 19 or total_sell_capacity <= 0:
                    break
                qty = min(volume, min(total_sell_capacity, limit + pos))
                if qty <= 0:
                    break
                orders.append(Order(symbol, bid, -qty))
                pos -= qty
                total_sell_capacity -= qty



        # Small passive inventory-reducing quotes around the long-run value.
        buy_ordered = sum(order.quantity for order in orders if order.quantity > 0)
        sell_ordered = -sum(order.quantity for order in orders if order.quantity < 0)
        if start_pos + buy_ordered < limit:
            # Extra buy tier at fair-13 for more competition fills
            bid0 = fair - 13
            qty0 = min(8, limit - start_pos - buy_ordered)
            if qty0 > 0:
                orders.append(Order(symbol, bid0, qty0))
            bid = fair - 14
            qty = min(10, limit - start_pos - buy_ordered - qty0)
            if qty > 0:
                orders.append(Order(symbol, bid, qty))
            # Second buy tier at better price
            bid2 = fair - 15
            qty2 = min(10, limit - start_pos - buy_ordered - qty0 - qty)
            if qty2 > 0:
                orders.append(Order(symbol, bid2, qty2))
            # Third buy tier
            bid3 = fair - 16
            qty3 = min(25, limit - start_pos - buy_ordered - qty0 - qty - qty2)
            if qty3 > 0:
                orders.append(Order(symbol, bid3, qty3))


        if start_pos - sell_ordered > -limit:
            ask = fair + 28
            qty = min(13, limit + start_pos - sell_ordered)
            orders.append(Order(symbol, ask, -qty))
            # Second tier sell at better price for more fills
            ask2 = fair + 30
            qty2 = min(50, limit + start_pos - sell_ordered - qty)
            if qty2 > 0:
                orders.append(Order(symbol, ask2, -qty2))
            # If long heavy, post at fair+17 to reduce inventory faster
            if start_pos > 5:
                ask3 = fair + 19
                qty3 = min(start_pos - 0, limit + start_pos - sell_ordered - qty - qty2)
                if qty3 > 0:
                    orders.append(Order(symbol, ask3, -qty3))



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
                qty = min(volume, min(50, limit + pos))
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
