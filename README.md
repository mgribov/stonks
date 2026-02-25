# Stonks

A Python CLI for paper trading, portfolio analysis, and stock strategy research.

---

## Tools

### `stonks.py` — Portfolio analysis CLI

```bash
pip install -r requirements.txt
```

#### Commands

```bash
# Per-position commands
python3 stonks.py portfolio --csv trades.csv          # P&L overview for all positions
python3 stonks.py simulate  --csv trades.csv [TICKER] # Monte Carlo price projections (6m/1y/2y/5y)
python3 stonks.py strategy  --csv trades.csv [TICKER] # Technical-analysis strategy recommendations
python3 stonks.py analyze   --csv trades.csv [TICKER] # simulate + strategy combined

# Portfolio-level commands
python3 stonks.py overview  --csv trades.csv          # Historical value, risk metrics, benchmark comparison
python3 stonks.py autotrade --csv trades.csv          # Automated trade proposals + portfolio simulation
python3 stonks.py scout AAPL NVDA MSFT                # Scout up to 5 tickers and simulate the portfolio
```

`TICKER` is optional on `simulate`, `strategy`, and `analyze`; omit to process every ticker in the CSV.

---

#### `overview`

Reconstructs the portfolio's daily value history by replaying all trades, then displays:

- Unicode sparkline of portfolio value over time with total return
- Risk metrics: CAGR, Total Return, Annualised Volatility, Sharpe, Sortino, Max Drawdown, Calmar, VaR 95%, CVaR 95%, Beta and Alpha vs S&P 500
- Benchmark comparison table against S&P 500, NASDAQ, and Dow Jones (total return, CAGR, excess return)

---

#### `autotrade`

Scores every open position with a horizon-weighted composite of RSI, MACD, SMA, and Bollinger Band signals, then generates trade proposals:

| Score | Action |
|---|---|
| ≥ +5 | BUY Strong — add 5% of portfolio value |
| ≥ +3 | BUY Moderate — add 3% of portfolio value |
| ≤ −3 | SELL Partial — sell 25% of position |
| ≤ −4 | SELL Moderate — sell 50% of position |
| ≤ −6 | SELL Full — sell 100% of position |

After generating proposals, runs correlated GBM portfolio simulations for both the current and proposed portfolios across all four horizons.

| Option | Default | Notes |
|---|---|---|
| `--horizon` | `6m` | Scoring horizon: `6m`, `1y`, `2y`, `5y` |

---

#### `scout`

Adds up to 5 tickers as Buy trades at today's current market price, then shows:

- Scouted-positions table: company name, sector, exchange, live price, shares, total cost, per-indicator scores (RSI / MACD / SMA / BB), and weighted 6m composite score
- Correlated GBM portfolio simulation across all four horizons
- Without `--csv`: full per-ticker strategy panels for each horizon

| Option | Default | Notes |
|---|---|---|
| `--shares N` | `10` | Shares to add per ticker; fractional values allowed |
| `--csv PATH` | — | Merge picks into an existing portfolio; omit to analyse picks in isolation |

```bash
python3 stonks.py scout AAPL NVDA MSFT
python3 stonks.py scout AAPL NVDA --shares 5
python3 stonks.py scout GOOGL AMZN TSLA --csv ira.csv --shares 20
```

---

#### Injecting hypothetical trades (`--trade`)

`overview` and `autotrade` accept one or more `--trade` flags to inject hypothetical trades before any computation. This enables what-if analysis without modifying the CSV file.

```bash
# What if I buy 3 NVDA at $135 today?
python3 stonks.py overview  --csv ira.csv --trade "NVDA,3,135.00"

# Sell AMZN and add GOOGL — how do proposals change?
python3 stonks.py autotrade --csv ira.csv \
  --trade "AMZN,1,225.00,Sell" \
  --trade "GOOGL,2,180.00"

# Backdate a trade with explicit date (5-field format)
python3 stonks.py overview  --csv ira.csv --trade "MSFT,2,03/15/25,410.00,Buy"
```

| Fields | Format | Date | Type |
|---|---|---|---|
| 3 | `TICKER,SHARES,PRICE` | today | Buy |
| 4 | `TICKER,SHARES,PRICE,TYPE` | today | explicit |
| 5 | `TICKER,SHARES,DATE,PRICE,TYPE` | explicit | explicit |

`--trade` is repeatable. The `DATE` field accepts the same formats as the trades CSV (`MM/DD/YY` or ISO).

---

#### Trades CSV format (no header row)

```
AAPL,10,2025-11-15 09:30:00,228.52,Buy
AAPL,3,02/12/26,265.00,Sell
```

Columns: `ticker, shares, date, price, trade_type`

| Column | Notes |
|---|---|
| `ticker` | Stock symbol, case-insensitive |
| `shares` | Quantity; fractional shares accepted (e.g. `0.017`) |
| `date` | `MM/DD/YY` (e.g. `02/12/26`) **or** ISO datetime (e.g. `2026-01-01 12:00:00`). Mixed formats in the same file are fine. |
| `price` | Execution price. `$` signs and commas are stripped automatically. |
| `trade_type` | `Buy` or `Sell` (case-insensitive). Omitting this column (4-column CSV) treats all rows as Buy. |

Multiple rows for the same ticker are processed chronologically with the **running average-cost method**: each Sell realises P&L at the average cost of the open position at that moment. Fully-closed positions (net shares = 0) are excluded from portfolio display.

---

### `extract_trades.py` — Brokerage screenshot → CSV

Extracts trade data from a brokerage trade-history **screenshot** (PNG, JPG, WEBP, or GIF) using Claude's vision API and writes a stonks-compatible CSV.

**Requirements**

- `anthropic` Python package (`pip install anthropic` or `pip install -r requirements.txt`)
- An Anthropic API key — set the `ANTHROPIC_API_KEY` environment variable, or pass `--api-key`

**Usage**

```bash
# Writes ira.csv next to ira.png (default output name = image name + .csv)
python3 extract_trades.py ira.png

# Specify output path
python3 extract_trades.py ira.png -o my_trades.csv

# Print extracted CSV to stdout without writing a file
python3 extract_trades.py ira.png --show

# Pass API key inline
python3 extract_trades.py ira.png --api-key sk-ant-...
```

**What it extracts**

| Source column | CSV column | Notes |
|---|---|---|
| Symbol | `ticker` | Uppercased automatically |
| Quantity | `shares` | Preserves fractional values |
| Date | `date` | Kept in MM/DD/YY as shown; stonks parses it directly |
| Price executed | `price` | **Actual fill price** — for stop/limit orders this is the execution price, not the stop/limit price |
| Order type | `trade_type` | `Buy` or `Sell` |

Only rows with `Status = Executed` are included. Footnote symbols (`†`, `*`, `#`) are stripped from numeric values automatically.

**Model used:** `claude-haiku-4-5-20251001` (fast, low-cost vision model).

```bash
export ANTHROPIC_API_KEY=sk-ant-...
python3 extract_trades.py ira.png
python3 stonks.py portfolio --csv ira.csv
```

---

## 1. Introduction

| **Audience** | **Goal** | **Assumptions** |
|--------------|----------|-----------------|
| **Human traders** | 5 practical algorithmic approaches to *maximize unrealized gains* in a 1‑year horizon | • 1‑year rolling window <br>• US equity universe (e.g. S&P 500) <br>• Use of daily close data (higher‑frequency strategies can be added) <br>• Transaction costs ≈ 0.05 % per trade <br>• Capital: 1 M USD (used for position‑sizing examples) |
| **Code‑generating LLMs** | Provide concrete, ready‑to‑run Python snippets, API calls, and instructions on how to plug the snippets into a backtesting/execution pipeline | • Libraries listed below <br>• Pseudo‑code can be easily expanded <br>• Data access methods (CSV, AlphaVantage, Polygon, Alpaca, etc.) |

> **Why “unrealized gains”?**  
> The focus is on *capturing* profits *before* the position is closed. That means the strategy should:  
> • Be aggressive enough to exploit temporary mis‑pricings <br>• Use tight stop‑losses / trailing stops <br>• Have a well‑defined holding‑period or exit rule <br>• Re‑balance at a frequency that maximizes the **average** profit per trade over the year.

> **What “top 5” means**  
> Not a ranking but a *set* of complementary approaches that together cover different market regimes (trending, mean‑reverting, high‑volatility, etc.).  

---

## 2. Common Ingredients for All Strategies  

| Component | Why it matters | Typical tools |
|-----------|----------------|---------------|
| **Data ingestion** | Clean, consistent OHLCV data is the foundation | `pandas`, `yfinance`, `alpaca_trade_api`, `polygon.io`, `Polygon`, `turboview` |
| **Feature engineering** | Signals must be quantitative and repeatable | `ta`, `pandas_ta`, `numpy`, `scipy`, `statsmodels` |
| **Signal generation** | Core logic of each strategy | Custom Python, `backtrader`, `zipline`, `freqtrade`, `QuantConnect` |
| **Back‑testing** | Validate strategy performance | `backtrader`, `zipline`, `bt`, `pyfolio` |
| **Execution & risk** | Translate signals to live trades with size constraints | `alpaca_trade_api`, `ib_insync`, `backtrader` brokers, `pyfolio` for risk |
| **Evaluation** | Metrics that matter to a 1‑year horizon | Sharpe, Sortino, Calmar, Win‑Rate, Avg Gain/Avg Loss, Max Drawdown |

---

## 3. Strategy 1 – Trend‑Following (Momentum)

| Feature | Details |
|---------|---------|
| **Core idea** | Capture the *persistent* price direction. |
| **Signal** | Dual‑Moving‑Average crossover (fast vs slow). |
| **Entry** | `FastMA > SlowMA` → long; `FastMA < SlowMA` → short. |
| **Exit** | Opposite crossover or stop‑loss (`ATR * k`). |
| **Position sizing** | Kelly‑based or volatility‑based (e.g. `size = capital * (ATR / price)`). |

### 3.1 Pseudo‑code (Python)

```python
import pandas as pd
import numpy as np
import talib as ta

def build_momentum(df, fast=50, slow=200, atr_mult=2):
    df['fast_ma'] = ta.SMA(df['Close'], timeperiod=fast)
    df['slow_ma'] = ta.SMA(df['Close'], timeperiod=slow)
    df['atr'] = ta.ATR(df['High'], df['Low'], df['Close'], timeperiod=14)

    # Signal
    df['signal'] = np.where(df['fast_ma'] > df['slow_ma'], 1, -1)
    # Ensure no position change on flat
    df['signal'] = df['signal'].replace(0, df['signal'].shift(1))

    # Stop‑loss based on ATR
    df['stop'] = df.apply(
        lambda x: x['Close'] - atr_mult*x['atr'] if x['signal']==1 
                  else x['Close'] + atr_mult*x['atr'],
        axis=1)

    return df
```

### 3.2 Backtest with `backtrader`

```python
import backtrader as bt

class MomentumStrategy(bt.Strategy):
    params = dict(fast=50, slow=200, atr_mult=2)

    def __init__(self):
        self.fast = bt.indicators.SMA(self.data.close, period=self.params.fast)
        self.slow = bt.indicators.SMA(self.data.close, period=self.params.slow)
        self.atr = bt.indicators.ATR(self.data, period=14)
        self.crossover = bt.indicators.CrossOver(self.fast, self.slow)

    def next(self):
        if not self.position:
            if self.crossover > 0:  # long
                size = self.broker.getcash() * 0.01 / self.data.close[0]  # 1% per trade
                self.buy(size=size)
            elif self.crossover < 0:  # short
                size = self.broker.getcash() * 0.01 / self.data.close[0]
                self.sell(size=size)
        else:
            # Exit if crossback or ATR stop
            if (self.position.size>0 and self.crossover < 0) or \
               (self.position.size<0 and self.crossover > 0):
                self.close()
```

### 3.3 Risk Controls  

| Control | Implementation |
|---------|----------------|
| **Maximum position size** | 5 % of equity per symbol |
| **Maximum drawdown** | 20 % from peak equity |
| **Trailing stop** | `ATR * 1.5` |
| **Daily loss limit** | 1.5 % of equity |

---

## 4. Strategy 2 – Mean‑Reversion (Statistical Arbitrage)

| Feature | Details |
|---------|---------|
| **Core idea** | Prices revert to a mean; exploit short‑term over‑extensions. |
| **Signal** | Z‑score of the spread between two correlated stocks (Pair Trading). |
| **Entry** | `z > +2` → short spread; `z < -2` → long spread. |
| **Exit** | `z` crosses zero or `|z| < 0.5`. |
| **Position sizing** | Fixed dollar amount per pair or Kelly based on spread variance. |

### 4.1 Cointegration Test

```python
import statsmodels.api as sm

def cointegrated_pairs(df, tickers, max_lag=10, alpha=0.05):
    pairs = []
    for i in range(len(tickers)):
        for j in range(i+1, len(tickers)):
            X = df[tickers[i]]
            Y = df[tickers[j]]
            R = sm.tsa.stattools.coint(X, Y, maxlag=max_lag, signif=alpha)
            if R[1] < alpha:
                pairs.append((tickers[i], tickers[j], R[0]))
    return pairs
```

### 4.2 Spread & Z‑score

```python
def spread_and_zscore(df, long, short, span=60):
    X = df[long]
    Y = df[short]
    beta, _, _, _ = sm.OLS(X, sm.add_constant(Y)).fit().params
    spread = X - beta*Y
    mean = spread.rolling(span).mean()
    std = spread.rolling(span).std()
    z = (spread - mean)/std
    return z
```

### 4.3 Backtest Outline (Python)

```python
for pair in pairs:
    z = spread_and_zscore(price_df, pair[0], pair[1])
    # generate trades
    entry_long  = z < -2
    entry_short = z > 2
    exit_trade  = abs(z) < 0.5
    # Use `zipline` or `bt` to simulate
```

### 4.4 Risk Controls  

| Control | Implementation |
|---------|----------------|
| **Spread exposure** | No more than 10 % of equity across all pairs |
| **Stop‑loss** | `z` hits ±4 |
| **Daily limit** | Max 5 pairs per day |
| **Re‑balancing** | Monthly, recompute betas |

---

## 5. Strategy 3 – Machine‑Learning Forecasting

| Feature | Details |
|---------|---------|
| **Core idea** | Predict next‑day return or direction using supervised learning. |
| **Features** | Technical indicators (SMA, RSI, MACD, ATR), lagged returns, volume, sentiment (optional). |
| **Model** | Gradient‑Boosted Trees (`XGBoost`) + LSTM (for sequence). |
| **Entry** | Predicted return > 0.5 % → long; < -0.5 % → short. |
| **Exit** | Prediction changes sign or threshold not met. |
| **Position sizing** | Allocate `beta * (pred_std / price)` where `beta` is risk‑aversion coefficient. |

### 5.1 Feature Engineering

```python
def build_features(df):
    df['SMA10'] = df['Close'].rolling(10).mean()
    df['SMA50'] = df['Close'].rolling(50).mean()
    df['RSI']   = ta.RSI(df['Close'], timeperiod=14)
    df['MACD']  = ta.MACD(df['Close'])[0]
    df['ATR']   = ta.ATR(df['High'], df['Low'], df['Close'], timeperiod=14)
    df['Return'] = df['Close'].pct_change()
    df = df.dropna()
    return df
```

### 5.2 XGBoost Classifier

```python
import xgboost as xgb
from sklearn.model_selection import train_test_split
from sklearn.metrics import roc_auc_score

df = build_features(price_df)
X = df[['SMA10','SMA50','RSI','MACD','ATR']]
y = (df['Return'] > 0.005).astype(int)  # 0.5 % threshold

X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, shuffle=False)
model = xgb.XGBClassifier(max_depth=4, n_estimators=200, learning_rate=0.1)
model.fit(X_train, y_train)
pred = model.predict_proba(X_test)[:,1]
print('AUC:', roc_auc_score(y_test, pred))
```

### 5.3 LSTM Sequence Model

```python
import tensorflow as tf
from tensorflow.keras.models import Sequential
from tensorflow.keras.layers import LSTM, Dense

def create_lstm_dataset(series, window=30):
    X, y = [], []
    for i in range(len(series)-window):
        X.append(series[i:i+window])
        y.append(series[i+window])
    return np.array(X), np.array(y)

prices = price_df['Close'].values
X_seq, y_seq = create_lstm_dataset(prices)
X_train, X_test, y_train, y_test = train_test_split(X_seq, y_seq, test_size=0.2, shuffle=False)

model = Sequential([LSTM(32, input_shape=(X_train.shape[1],1)), Dense(1, activation='linear')])
model.compile(optimizer='adam', loss='mse')
model.fit(X_train, y_train, epochs=20, batch_size=32, validation_split=0.1)
pred = model.predict(X_test)
```

### 5.4 Risk Controls  

| Control | Implementation |
|---------|----------------|
| **Signal confidence** | Only trade if probability > 0.65 |
| **Maximum turnover** | ≤ 20 % of portfolio per month |
| **Dynamic stop‑loss** | 1.5 × volatility (computed from `ATR`) |
| **Model drift detection** | Re‑train every 60 days; if AUC drops > 5 % → halt |

---

## 6. Strategy 4 – Multi‑Factor (Fundamental + Technical + Sentiment)

| Feature | Details |
|---------|---------|
| **Core idea** | Blend long‑term fundamentals (value, growth) with short‑term technical momentum & sentiment. |
| **Factors** | Fama‑French 5‑factor + Momentum, Volatility, Analyst Upgrade/Downgrade, News Sentiment. |
| **Scoring** | Normalize each factor, weight them (e.g. 0.4 Momentum, 0.3 Value, 0.2 Growth, 0.1 Sentiment). |
| **Signal** | Rank all stocks; go long top‑10, short bottom‑10. |
| **Exit** | Re‑balance monthly; stop‑loss 2 × ATR. |

### 6.1 Data Acquisition

| Data | Source |
|------|--------|
| Fundamentals | `yfinance`, `intrinio`, `alphavantage`, `finnhub`. |
| Analyst actions | `alphavantage` `COMPANY_SENTIMENT`, `finviz` `analyst_upgrades`. |
| News sentiment | `newsapi.org`, `reuters`, or `open-source` `tweepy` + `VADER`. |

### 6.2 Factor Construction (Python)

```python
def construct_factors(df):
    # 1. Value
    df['pb'] = df['Close'] / df['BookValuePerShare']
    df['value'] = -df['pb'].rank()  # lower PB = higher value

    # 2. Growth
    df['eps_growth'] = df['EPS'].pct_change(1)  # simple
    df['growth'] = df['eps_growth'].rank()

    # 3. Momentum
    df['mom_20'] = df['Close'].pct_change(20).rank()
    df['mom_60'] = df['Close'].pct_change(60).rank()
    df['momentum'] = (df['mom_20'] + df['mom_60'])/2

    # 4. Volatility
    df['vol'] = df['Close'].pct_change().rolling(20).std()
    df['vol_adj'] = -df['vol'].rank()  # lower vol better

    # 5. Sentiment
    df['sentiment'] = df['NewsSentiment'].rank()

    # Weighted score
    df['score'] = (0.3*df['value'] + 0.2*df['growth'] +
                   0.4*df['momentum'] + 0.05*df['vol_adj'] +
                   0.05*df['sentiment'])
    return df
```

### 6.3 Backtest (Backtrader)

```python
class MultiFactorStrategy(bt.Strategy):
    params = dict(risk_per_trade=0.02, rebal_monthly=True)

    def __init__(self):
        self.rebalance_timer = 0

    def next(self):
        self.rebalance_timer += 1
        if self.rebalance_timer >= 21:  # roughly monthly
            self.rebalance_timer = 0
            # fetch factor data for all tickers
            scores = factor_df.iloc[-1]  # pre‑computed DataFrame
            longs  = scores.nlargest(10).index.tolist()
            shorts = scores.nsmallest(10).index.tolist()
            # Close all
            for pos in self.positions:
                self.close(pos)
            # Enter
            for s in longs:
                size = self.broker.getcash() * self.params.risk_per_trade / self.data[s].close[0]
                self.buy(data=self.data[s], size=size)
            for s in shorts:
                size = self.broker.getcash() * self.params.risk_per_trade / self.data[s].close[0]
                self.sell(data=self.data[s], size=size)
```

### 6.4 Risk Controls  

| Control | Implementation |
|---------|----------------|
| **Diversification** | Max 20 % per sector. |
| **Maximum exposure** | ≤ 30 % of portfolio in any single security. |
| **Stop‑loss** | 3 × ATR. |
| **Monthly rebalance** | Limit transaction costs. |

---

## 7. Strategy 5 – Volatility‑Breakout (ATR‑Based)

| Feature | Details |
|---------|---------|
| **Core idea** | Trade on large daily moves that exceed the normal volatility range. |
| **Signal** | If close > upper band (`mid + k*ATR`) → long; if close < lower band → short. |
| **Exit** | Reverse band crossing or trailing stop of 1 × ATR. |
| **Position sizing** | `size = capital * (ATR / price)` (higher volatility → larger size). |

### 7.1 Implementation (Pandas)

```python
def atr_breakout(df, k=2):
    df['mid'] = (df['High'] + df['Low'])/2
    df['upper'] = df['mid'] + k*df['ATR']
    df['lower'] = df['mid'] - k*df['ATR']

    df['signal'] = np.where(df['Close'] > df['upper'], 1,
                    np.where(df['Close'] < df['lower'], -1, 0))
    return df
```

### 7.2 Backtest (Backtrader)

```python
class VolatilityBreakout(bt.Strategy):
    params = dict(k=2, atr_period=14)

    def __init__(self):
        self.atr = bt.indicators.ATR(self.data, period=self.params.atr_period)
        self.mid = (self.data.high + self.data.low)/2
        self.upper = self.mid + self.params.k * self.atr
        self.lower = self.mid - self.params.k * self.atr
        self.crossover_long = bt.indicators.CrossOver(self.data.close, self.upper)
        self.crossover_short = bt.indicators.CrossOver(self.data.close, self.lower)

    def next(self):
        if not self.position:
            if self.crossover_long > 0:
                size = self.broker.getcash() * (self.atr[0]/self.data.close[0]) * 0.01
                self.buy(size=size)
            elif self.crossover_short < 0:
                size = self.broker.getcash() * (self.atr[0]/self.data.close[0]) * 0.01
                self.sell(size=size)
        else:
            # Exit when band crossed back
            if self.position.size>0 and self.crossover_long < 0:
                self.close()
            elif self.position.size<0 and self.crossover_short > 0:
                self.close()
```

### 7.3 Risk Controls  

| Control | Implementation |
|---------|----------------|
| **Maximum volatility exposure** | Cap at 15 % of equity. |
| **Trailing stop** | `ATR * 1.5`. |
| **Position‑size limit** | 3 % per trade. |

---

## 8. Combining Strategies – A Portfolio Approach  

| Idea | Implementation |
|------|----------------|
| **Strategy‑level weighting** | Allocate 25 % to each strategy (sum = 100 %). |
| **Dynamic weighting** | Use recent performance (e.g. 3‑month Sharpe) to rebalance weights. |
| **Risk‑parity** | Target equal dollar volatility per strategy. |
| **Cross‑check** | Avoid overlapping long/short signals on the same ticker to reduce net exposure. |

### 8.1 Sample Risk‑Parity Allocation

```python
strategies = ['momentum','pair','ml','multifactor','volbreak']
vols = pd.Series([0.12,0.15,0.10,0.18,0.07], index=strategies)  # annual vol
weights = 1/vols
weights = weights/weights.sum()  # sum to 1
```

Use these weights to scale the *cash* allocated to each strategy before feeding it into the respective backtester or live broker.

---

## 9. Execution & Live Deployment

| Step | Tool | Example |
|------|------|---------|
| **Broker API** | Alpaca (paper) | `alpaca_trade_api` |
| **Order routing** | `backtrader` + `AlpacaBroker` | `cerebro.broker = AlpacaBroker(api_key, api_secret, paper=True)` |
| **Order sizing** | Use portfolio manager in `bt` or custom logic | `size = capital * weight * risk_per_trade / price` |
| **Latency** | Use WebSocket for live market data (`alpaca` streaming) | `client = websocket.ClientApp(...)` |
| **Error handling** | Retry on connectivity loss, check order status | `if order.status != 'filled': retry()` |
| **Monitoring** | Grafana + InfluxDB + custom dashboards | Log every order, P&L, drawdown. |

### 9.1 Example Live Skeleton

```python
import alpaca_trade_api as tradeapi
from backtrader import cerebro

api = tradeapi.REST(key_id, key_secret, base_url='https://paper-api.alpaca.markets')
cerebro.broker = AlpacaBroker(api, base_price=1.0)  # no commission for paper

# Attach all strategy classes
cerebro.addstrategy(MomentumStrategy)
cerebro.addstrategy(PairStrategy)
# …

cerebro.run()
```

---

## 10. Evaluation & Performance Metrics (1‑Year Horizon)

| Metric | What it shows | Typical threshold |
|--------|---------------|-------------------|
| **Annualized Return** | Overall profitability | ≥ 15 % |
| **Annualized Volatility** | Risk of returns | ≤ 20 % |
| **Sharpe Ratio** | Return per unit risk | ≥ 1.0 |
| **Sortino Ratio** | Penalises downside | ≥ 1.5 |
| **Calmar Ratio** | Return / Max Drawdown | ≥ 2.0 |
| **Win‑Rate** | % profitable trades | ≥ 55 % |
| **Avg Trade Profit** | Dollar per trade | > $50 (for 1 M capital) |
| **Max Drawdown** | Largest equity dip | < 30 % |

**Backtest checklist**

1. **Out‑of‑sample** – use a rolling‑window test (e.g. train 3 months, test 1 month).
2. **Transaction cost modeling** – add fixed/variable fees, slippage.
3. **Look‑ahead bias** – ensure signals use only past data.
4. **Data‑snooping** – limit number of hyper‑parameters.
5. **Re‑balancing** – confirm frequency and method.

---

## 11. Common Pitfalls & Mitigation

| Pitfall | Why it hurts | Fix |
|---------|--------------|-----|
| **Overfitting** | Model captures noise, fails live | Cross‑validation, regularization, reduce features |
| **Look‑ahead bias** | Using future data in signal | Enforce `shift(-1)` or use `zipline`’s `next` logic |
| **Inadequate risk management** | Large drawdown | Strict position‑size limits, stop‑loss, dynamic volatility scaling |
| **Ignoring transaction costs** | Over‑optimistic backtest | Add realistic commission and slippage in backtest |
| **Insufficient data** | Short training period | Use at least 3–5 years of daily data |
| **Missing regime shifts** | Strategy fails in different market phases | Combine complementary strategies, use regime detection |

---

## 12. Next Steps & Extensions  

1. **Incorporate Alternative Data** – earnings calendar, macro indicators, social media sentiment.
2. **Optimize hyper‑parameters** – Bayesian optimization (`optuna`) or evolutionary algorithms.
3. **Add options overlays** – volatility‑neutral trades (e.g., straddles) when ATR spikes.
4. **Deploy on cloud** – Use AWS Lambda + SQS for scalable signal generation.
5. **Automated monitoring** – Set alerts when drawdown exceeds 20 %, or when a strategy underperforms relative to its target.

---

## 13. Quick Reference Cheat Sheet  

| Strategy | Core Signal | Key Indicator | Typical Entry | Typical Exit | Risk Control |
|----------|-------------|---------------|---------------|--------------|--------------|
| Trend‑Following | Dual‑MA crossover | SMA/EMA | Fast>Slow | Crossback / ATR stop | Max 5 % per symbol |
| Mean‑Reversion | Pair Z‑score | Cointegration + Bollinger | z<-2 / z>2 | z≈0 | Stop if z>±4 |
| ML Forecast | Predicted return | XGBoost / LSTM | Prob>0.65 | Prob changes sign | Confidence filter |
| Multi‑Factor | Weighted score | Fama‑French + Momentum + Sentiment | Top‑10 long / Bottom‑10 short | Monthly rebalance | Sector cap 20 % |
| Volatility Breakout | ATR breakout | ATR bands | Close>upper / <lower | Band reversal / trailing stop | Max 3 % per trade |

---

### TL;DR  

1. **Momentum** and **mean‑reversion** form the backbone of classic algo trading.  
2. **ML** adds predictive power but needs rigorous validation.  
3. **Multi‑factor** blends long‑term fundamentals with short‑term signals.  
4. **Volatility breakout** exploits large daily moves.  
5. **Risk‑parity** or **dynamic weighting** turns these into a diversified 1‑year machine‑learning‑augmented portfolio.  

Follow the backtesting checklist, enforce transaction‑cost modeling, and deploy with a robust broker API. With careful risk controls, you can aim for **unrealized gains that stay unrealized until your strategy tells you it’s time to lock them in**.