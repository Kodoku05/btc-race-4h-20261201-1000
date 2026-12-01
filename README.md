# BTC scalp race bot

A deterministic Python bot for the make.fun bars replay race. It reads the hello message, answers every batch with orders for the latest bar, and uses only the Python standard library.

Strategy: enter in two tranches, hold the core position, churn a small slice every 16 bars to keep trade count up, and exit the core only after a 380 bps fall from the peak close before re-entering. The design maximises paper PnL for a ranked race rather than protecting capital.
