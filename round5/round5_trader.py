import json, math
from typing import Dict, List

try:
    from datamodel import Order, OrderDepth, TradingState
except ImportError:
    class Order:
        def __init__(self, symbol, price, quantity):
            self.symbol = symbol; self.price = price; self.quantity = quantity
    class OrderDepth:
        def __init__(self):
            self.buy_orders = {}; self.sell_orders = {}
    class TradingState:
        def __init__(self):
            self.order_depths = {}; self.position = {}
            self.traderData = ""; self.timestamp = 0
            self.own_trades = {}; self.market_trades = {}
            self.listings = {}; self.observations = {}


POS_LIMIT = 10
ENTRY_TS_MAX = 500
EXIT_TS_MIN = 999000

# ── Adaptive EMA hyper-params ─────────────────────────────────────────────────
ALPHA   = 0.001   # EMA learning rate (~1000 tick memory)
WARMUP  = 200     # ticks before trading starts (safe with correct pv init)
SUM_Z   = 0.75    # z-score threshold for sum pairs (sweep: 0.75 > 1.0 > 1.25)
DIFF_Z  = 1.5     # z-score threshold for diff pairs
EXIT_Z  = 0.10    # z-score below which position is closed

# ── STRATEGY 1: TREND ─────────────────────────────────────────────────────────
# Products with consistent same-sign daily drift across all 3 historical days.
# Enter aggressively at day open (ts ≤ 500), hold, close at day end (ts ≥ 999000).
TREND_PRODUCTS = {
    "GALAXY_SOUNDS_BLACK_HOLES": +1,   # drifts: +1446, +688, +1320
    "OXYGEN_SHAKE_GARLIC":       +1,   # drifts: +1828, +111, +1958
    "UV_VISOR_RED":              +1,   # drifts: +842, +182, +698
    "SNACKPACK_STRAWBERRY":      +1,   # drifts: +436, +358, +98
    "MICROCHIP_OVAL":            -1,   # drifts: -744, -1824, -1898
    "PEBBLES_XS":                -1,   # drifts: -1952, -1204, -824
    "SNACKPACK_PISTACHIO":       -1,   # drifts: -489, -124, -282
}

# ── STRATEGY 2: ADAPTIVE EMA PAIRS ───────────────────────────────────────────
# No hardcoded means. EMA tracks running mean/variance per pair within each day.
# Signal: mid_a + mid_b (sum) or mid_a - mid_b (diff).
# Entry: |z| > SUM_Z or DIFF_Z  →  sell expensive / buy cheap
# Exit:  |z| < EXIT_Z           →  unwind to flat
#
# 4 pairs removed vs. original — consistently negative across all 3 historical days:
#   GALAXY_SOUNDS_SOLAR_WINDS + SOLAR_FLAMES (sum)
#   PANEL_1X2 + PANEL_2X2 (sum)
#   UV_VISOR_YELLOW + UV_VISOR_ORANGE (diff)
#   GALAXY_SOUNDS_DARK_MATTER + PLANETARY_RINGS (diff)
PAIRS = [
    ("PANEL_4X4",                    "PANEL_2X4",                     "sum"),
    ("PEBBLES_S",                    "PEBBLES_M",                     "sum"),
    ("ROBOT_VACUUMING",              "ROBOT_MOPPING",                 "sum"),
    ("TRANSLATOR_SPACE_GRAY",        "TRANSLATOR_VOID_BLUE",          "sum"),
    ("UV_VISOR_AMBER",               "UV_VISOR_MAGENTA",              "sum"),
    ("ROBOT_DISHES",                 "ROBOT_LAUNDRY",                 "sum"),
    ("TRANSLATOR_ASTRO_BLACK",       "TRANSLATOR_ECLIPSE_CHARCOAL",   "sum"),
    ("OXYGEN_SHAKE_EVENING_BREATH",  "OXYGEN_SHAKE_MINT",             "sum"),
    ("SNACKPACK_CHOCOLATE",          "SNACKPACK_VANILLA",             "diff"),
    ("SLEEP_POD_LAMB_WOOL",          "SLEEP_POD_NYLON",               "diff"),
    ("PEBBLES_XL",                   "OXYGEN_SHAKE_CHOCOLATE",        "diff"),
    ("MICROCHIP_SQUARE",             "TRANSLATOR_GRAPHITE_MIST",      "diff"),
    ("MICROCHIP_RECTANGLE",          "OXYGEN_SHAKE_MORNING_BREATH",   "diff"),
    ("MICROCHIP_TRIANGLE",           "ROBOT_IRONING",                 "diff"),
    ("SLEEP_POD_POLYESTER",          "SLEEP_POD_COTTON",              "diff"),
    ("PEBBLES_L",                    "SLEEP_POD_SUEDE",               "diff"),
    ("MICROCHIP_CIRCLE",             "SNACKPACK_RASPBERRY",           "diff"),
]

# ── STRATEGY 3: PASSIVE MARKET MAKING ────────────────────────────────────────
MM_ONLY_PRODUCTS = {"PANEL_1X4"}


class Trader:
    def run(self, state: TradingState):
        ts = state.timestamp
        orders: Dict[str, List] = {}

        # ── Load EMA state from traderData ────────────────────────────────────
        try:
            td = json.loads(state.traderData)
            pm = {int(k): v for k, v in td.get("pm", {}).items()}
            pv = {int(k): v for k, v in td.get("pv", {}).items()}
            pn = {int(k): v for k, v in td.get("pn", {}).items()}
        except Exception:
            pm, pv, pn = {}, {}, {}

        # ── 1. TREND FOLLOWING ────────────────────────────────────────────────
        for symbol, direction in TREND_PRODUCTS.items():
            od = state.order_depths.get(symbol)
            if not od or not od.buy_orders or not od.sell_orders:
                continue
            best_bid = max(od.buy_orders)
            best_ask = min(od.sell_orders)
            if best_ask <= best_bid:
                continue

            pos = state.position.get(symbol, 0)
            sym_orders = []

            if ts <= ENTRY_TS_MAX:
                target = direction * POS_LIMIT
                delta = target - pos
                if delta > 0:
                    qty = min(delta, POS_LIMIT - pos)
                    if qty > 0:
                        sym_orders.append(Order(symbol, best_ask + 2, qty))
                elif delta < 0:
                    qty = min(-delta, POS_LIMIT + pos)
                    if qty > 0:
                        sym_orders.append(Order(symbol, best_bid - 2, -qty))
            elif ts < EXIT_TS_MIN:
                # Keep building toward target — no EMA-based mid-day exits
                if direction > 0 and pos < POS_LIMIT:
                    sym_orders.append(Order(symbol, best_ask + 2, POS_LIMIT - pos))
                elif direction < 0 and pos > -POS_LIMIT:
                    sym_orders.append(Order(symbol, best_bid - 2, -(POS_LIMIT + pos)))
            else:
                if pos > 0:
                    sym_orders.append(Order(symbol, best_bid - 2, -pos))
                elif pos < 0:
                    sym_orders.append(Order(symbol, best_ask + 2, -pos))

            if sym_orders:
                orders[symbol] = sym_orders

        # ── 2. ADAPTIVE EMA PAIRS ─────────────────────────────────────────────
        for i, (sym_a, sym_b, kind) in enumerate(PAIRS):
            od_a = state.order_depths.get(sym_a)
            od_b = state.order_depths.get(sym_b)
            if not od_a or not od_b:
                continue
            if not od_a.buy_orders or not od_a.sell_orders:
                continue
            if not od_b.buy_orders or not od_b.sell_orders:
                continue

            bid_a = max(od_a.buy_orders)
            ask_a = min(od_a.sell_orders)
            bid_b = max(od_b.buy_orders)
            ask_b = min(od_b.sell_orders)
            if ask_a <= bid_a or ask_b <= bid_b:
                continue

            mid_a = (bid_a + ask_a) / 2.0
            mid_b = (bid_b + ask_b) / 2.0
            sig = (mid_a + mid_b) if kind == "sum" else (mid_a - mid_b)

            # EOD close: unwind all pair positions aggressively
            if ts >= EXIT_TS_MIN:
                pos_a = state.position.get(sym_a, 0)
                pos_b = state.position.get(sym_b, 0)
                if pos_a > 0:
                    orders[sym_a] = [Order(sym_a, bid_a, -pos_a)]
                elif pos_a < 0:
                    orders[sym_a] = [Order(sym_a, ask_a, -pos_a)]
                if pos_b > 0:
                    orders[sym_b] = [Order(sym_b, bid_b, -pos_b)]
                elif pos_b < 0:
                    orders[sym_b] = [Order(sym_b, ask_b, -pos_b)]
                continue

            # Update EMA (initialize on first tick)
            if i not in pm:
                pm[i] = sig
                # Init variance from price magnitude (true signal std ~0.5% of mid sum)
                # Previously used bid-ask spread which gave pv~1 vs true pv~10000 — 100x underestimate
                pv[i] = ((mid_a + mid_b) * 0.005) ** 2
                pn[i] = 0

            d = sig - pm[i]
            pm[i] += ALPHA * d
            pv[i] = (1.0 - ALPHA) * (pv[i] + ALPHA * d * d)
            pn[i] += 1

            if pn[i] < WARMUP:
                continue

            std = math.sqrt(max(pv[i], 1e-8))
            z = (sig - pm[i]) / std
            ez = SUM_Z if kind == "sum" else DIFF_Z

            pos_a = state.position.get(sym_a, 0)
            pos_b = state.position.get(sym_b, 0)

            if z > ez:
                ta, tb = (-POS_LIMIT, -POS_LIMIT) if kind == "sum" else (-POS_LIMIT, +POS_LIMIT)
            elif z < -ez:
                ta, tb = (+POS_LIMIT, +POS_LIMIT) if kind == "sum" else (+POS_LIMIT, -POS_LIMIT)
            elif abs(z) < EXIT_Z:
                ta, tb = 0, 0
            else:
                ta, tb = pos_a, pos_b   # hold

            orders_a: List = []
            orders_b: List = []

            delta_a = ta - pos_a
            if delta_a > 0:
                qty = min(delta_a, POS_LIMIT - pos_a)
                if qty > 0:
                    orders_a.append(Order(sym_a, ask_a, qty))
            elif delta_a < 0:
                qty = min(-delta_a, POS_LIMIT + pos_a)
                if qty > 0:
                    orders_a.append(Order(sym_a, bid_a, -qty))

            delta_b = tb - pos_b
            if delta_b > 0:
                qty = min(delta_b, POS_LIMIT - pos_b)
                if qty > 0:
                    orders_b.append(Order(sym_b, ask_b, qty))
            elif delta_b < 0:
                qty = min(-delta_b, POS_LIMIT + pos_b)
                if qty > 0:
                    orders_b.append(Order(sym_b, bid_b, -qty))

            if orders_a:
                orders[sym_a] = orders_a
            if orders_b:
                orders[sym_b] = orders_b

        # ── 3. PASSIVE MARKET MAKING ──────────────────────────────────────────
        for symbol in MM_ONLY_PRODUCTS:
            od = state.order_depths.get(symbol)
            if not od or not od.buy_orders or not od.sell_orders:
                continue
            best_bid = max(od.buy_orders)
            best_ask = min(od.sell_orders)
            if best_ask <= best_bid:
                continue
            pos = state.position.get(symbol, 0)
            sym_orders = []
            if pos < POS_LIMIT:
                sym_orders.append(Order(symbol, best_bid, 1))
            if pos > -POS_LIMIT:
                sym_orders.append(Order(symbol, best_ask, -1))
            if sym_orders:
                orders[symbol] = sym_orders

        # ── Persist EMA state for next tick ──────────────────────────────────
        new_td = json.dumps({"pm": pm, "pv": pv, "pn": pn})

        return orders, 0, new_td
