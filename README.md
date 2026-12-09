# alpaca-portfolio-snapshot

A small Python script that reads my Alpaca paper account and prints where it stands: equity, today's P&L, cash, positions by size, and my last few closed orders. It also warns me if one position is more than 20% of the account or if I'm using margin.

I wrote it to get used to Alpaca's Trading API and the alpaca-py SDK. It only reads. It never places or cancels orders, and it's hard-coded to the paper account.

## Run it

You need Python 3.10 or newer and a free paper API key from app.alpaca.markets.

```bash
pip install -r requirements.txt
cp .env.example .env   # then add your key and secret
python snapshot.py
```

Options: `--orders 25` for more order history, `--max-weight 15` for a tighter limit, `--json` for JSON output.

Your keys stay in `.env`, which git ignores.

## Notes

Alpaca sends money values as strings, so I convert them. Short positions come back negative, so I use absolute values for exposure. I left out a pattern day trader check because Alpaca removed those fields from account responses in July.

Tests are in `tests/` and run offline:

```bash
pip install -r requirements-dev.txt
pytest
```

## Next

Options positions (it shows them but has no Greeks yet), an equity curve from portfolio history, and a daily scheduled run.
