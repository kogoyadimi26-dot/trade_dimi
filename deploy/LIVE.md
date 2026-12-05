# Going live with a real-money Alpaca account

**Status: NOT enabled.** The bot runs on paper (`trade-dimi` on Fly). Live mode exists in
the code but is blocked unless two settings are present, and `fly.live.toml` has never
been deployed. Work through this list in order; do not skip the paper phase.

## 1. Gate: finish the paper phase first

- [ ] Paper bot has run unattended for **at least 4 weeks** with no crashes or Fly stops.
- [ ] You have read `logs` / `fly logs` for every cycle: orders match the signals,
      no duplicate orders, no unexpected errors.
- [ ] Paper results reviewed against buy & hold (`python -m trader.backtester`) and you
      are comfortable with the drawdowns, not just the returns.
- [ ] The paper account was reset to a realistic balance, so the 10% sizing and the
      12% / 30% / 5% caps were actually exercised.

## 2. Know the limits of this bot

- No stop losses. The daily loss halt only blocks *new buys*; it never sells.
- Market orders at the open can fill worse than paper shows.
- Accounts under **$25,000** (margin) are subject to the pattern day trader rule. A buy and
  a sell of the same symbol on one day counts as a day trade; the bot does not prevent that.
- Taxes and wash-sale rules apply to real trades.
- Start with money you can afford to lose entirely.

## 3. Prepare the live account (you, in the Alpaca dashboard)

- [ ] Open and fund a **live** Alpaca account. Keep the amount small to start.
- [ ] Generate **live** API keys (these are different from the paper keys).
- [ ] Never put live keys in git, in chat, or in the paper app.

## 4. Check the live keys read-only first

A dry-run reads the account and scores signals but places **no orders**. Put the live
keys and both settings in a *local* throwaway `.env` and run:

```
ALPACA_PAPER=false
CONFIRM_LIVE_TRADING=I_UNDERSTAND_THIS_USES_REAL_MONEY
```
```
python -m trader.main --dry-run
```
The log header must say `[LIVE REAL-MONEY account]` and show your real balance and positions.
Then delete that `.env` (or restore the paper one).

## 5. Deploy the live app (separate from paper)

```
fly apps create trade-dimi-live
fly volume create trader_live_data --size 1 --region iad -a trade-dimi-live
read -s "K?Live API key: "; echo
read -s "S?Live secret key: "; echo
fly secrets set ALPACA_API_KEY="$K" ALPACA_SECRET_KEY="$S" ALPACA_PAPER=false \
  CONFIRM_LIVE_TRADING=I_UNDERSTAND_THIS_USES_REAL_MONEY -a trade-dimi-live
unset K S
fly deploy -c fly.live.toml --ha=false -a trade-dimi-live
fly ssh console -a trade-dimi-live -C "python -m trader.main --dry-run"
```
Check that the dry-run output matches your real account before leaving it running.
Keep exactly **one** machine (`fly status -a trade-dimi-live`).

## 6. Kill switch

Stop all trading immediately:

```
fly machine stop <machine-id> -a trade-dimi-live
```
Then review and, if needed, close positions in the Alpaca dashboard (the bot does not
liquidate when stopped).

## 7. Keep the paper bot running

Leave `trade-dimi` (paper) running alongside, so you can keep comparing live results
against the same signals.
