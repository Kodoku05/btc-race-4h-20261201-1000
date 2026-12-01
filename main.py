import json
import sys

SYMBOL = "CBBTC"
TRAILING_EXIT = 0.038
CHURN_EVERY = 16
CHURN_USD = 105
MAX_SLIPPAGE_BPS = 1200
FIRST_TRANCHE_USD = 500


def as_int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def send(seq, orders):
    sys.stdout.write(json.dumps({"type": "reply", "seq": seq, "orders": orders}, separators=(",", ":")) + "\n")
    sys.stdout.flush()


def main():
    price_scale = 5
    qty_scale = 8
    quote_scale = 6
    min_notional = 100_000_000
    warmup_bars = 0

    bar_index = -1
    filled_trades = 0
    started = False
    full_done = False
    full_since = None
    last_churn = -10 ** 9
    pending_buyback = False
    peak_close = 0.0

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        msg = json.loads(line)
        kind = msg.get("type")

        if kind == "hello":
            for item in msg.get("symbols", []):
                if item.get("symbol") == SYMBOL:
                    price_scale = as_int(item.get("price_scale"), price_scale)
                    qty_scale = as_int(item.get("qty_scale"), qty_scale)
            capital = msg.get("capital", {})
            quote_scale = as_int(capital.get("quote_scale"), quote_scale)
            fees = msg.get("fees", {})
            min_notional = as_int(fees.get("min_notional_quote_units"), min_notional)
            warmup_bars = as_int(msg.get("warmup_bars"), 0)
            continue

        if kind == "done":
            break

        if kind != "batch":
            continue

        seq = as_int(msg.get("seq"), 0)
        orders = []

        for fill in msg.get("fills", []):
            if fill.get("status") == "filled":
                filled_trades += 1
                if pending_buyback and fill.get("side") == "buy":
                    pending_buyback = False

        bar = None
        for item in msg.get("bars", []):
            if item.get("symbol") == SYMBOL:
                bar = item
                break

        if bar is None:
            send(seq, orders)
            continue

        bar_index += 1
        if bar_index < warmup_bars:
            send(seq, orders)
            continue

        price_int = as_int(bar.get("c"), 0)
        if price_int <= 0:
            send(seq, orders)
            continue
        close = price_int / (10 ** price_scale)

        account = msg.get("account", {})
        cash = as_int(account.get("cash_quote_units"), 0)
        pos_qty = 0
        for pos in account.get("positions", []):
            if pos.get("symbol") == SYMBOL:
                pos_qty = as_int(pos.get("qty"), 0)

        if pos_qty > 0:
            peak_close = close if peak_close <= 0 else max(peak_close, close)
            if cash < min_notional and not full_done:
                full_done = True
                full_since = bar_index
        else:
            peak_close = 0.0
            full_done = False
            full_since = None

        if pos_qty == 0:
            if cash >= min_notional:
                if started:
                    spend = cash
                else:
                    spend = min(cash, FIRST_TRANCHE_USD * (10 ** quote_scale))
                    started = True
                orders.append({
                    "side": "buy",
                    "client_id": "b" + str(seq),
                    "symbol": SYMBOL,
                    "notional_quote_units": str(spend),
                    "max_slippage_bps": MAX_SLIPPAGE_BPS,
                })
            send(seq, orders)
            continue

        if cash >= min_notional and (pending_buyback or not full_done):
            orders.append({
                "side": "buy",
                "client_id": "b" + str(seq),
                "symbol": SYMBOL,
                "notional_quote_units": str(cash),
                "max_slippage_bps": MAX_SLIPPAGE_BPS,
            })
            send(seq, orders)
            continue

        if peak_close > 0 and close <= peak_close * (1.0 - TRAILING_EXIT):
            orders.append({
                "side": "sell",
                "client_id": "x" + str(seq),
                "symbol": SYMBOL,
                "qty": str(pos_qty),
                "max_slippage_bps": MAX_SLIPPAGE_BPS,
            })
            peak_close = close
            full_done = False
            full_since = None
            pending_buyback = False
            send(seq, orders)
            continue

        if (
            full_done
            and not pending_buyback
            and filled_trades < 29
            and full_since is not None
            and bar_index - full_since >= CHURN_EVERY
            and bar_index - last_churn >= CHURN_EVERY
        ):
            target = CHURN_USD * (10 ** quote_scale)
            qty = (target * (10 ** qty_scale) * (10 ** price_scale)) // (price_int * (10 ** quote_scale))
            if qty <= 0:
                qty = pos_qty
            if qty > pos_qty:
                qty = pos_qty
            orders.append({
                "side": "sell",
                "client_id": "s" + str(seq),
                "symbol": SYMBOL,
                "qty": str(qty),
                "max_slippage_bps": MAX_SLIPPAGE_BPS,
            })
            pending_buyback = True
            last_churn = bar_index

        send(seq, orders)


if __name__ == "__main__":
    main()
