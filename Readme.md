# Stock Downloader & Evaluator

This small project downloads and stores historical ETF/stock CSVs and evaluates each instrument with a composite Performance Rating (0–100) based on growth, efficiency, and resilience metrics.

Contents
- `downloader.py` — (not documented here) downloads or refreshes CSV files into `xetra_etf_data/`.
- `evaluator.py` — Computes a Performance Rating for each CSV and writes `performance_results.csv`.
- `all_tickers.csv` — Lookup table mapping ticker mnemonics to Instrument names, ISINs, etc.
- `xetra_etf_data/` — Directory of per-ticker CSV files (Date, Open, High, Low, Close, Volume, ...).
- `performance_results.csv` — Output produced by `evaluator.py` when run as a script.

Quick start

1. Install (recommended) a virtual environment and dependencies:

```powershell
python -m venv .venv
.\.venv\Scripts\activate
pip install pandas numpy yfinance
```

2. Ensure `all_tickers.csv` exists in the project root and your instrument CSVs are under `xetra_etf_data/`.
   This can be done by running `downloader.py` if you haven't already.

3. Run the evaluator to produce `performance_results.csv`:

```cmd
python evaluator.py
```

What `evaluator.py` does

- Scans `xetra_etf_data/` for CSV files.
- For each CSV it reads the `Close` series (index = Date) and computes 1-year and 5-year statistics when possible.
- Combines those statistics into a single Performance Rating (0–100) and writes a report.

Data expectations and early exits

- Each CSV must have a `Date` column and a `Close` column. `Date` is parsed as a datetime index.
- If a file is empty or has fewer than 250 rows, it is skipped (the evaluator returns `None` for that file).
- The evaluator requires at least ~7 days of data to compute a stat window, otherwise that window returns `None`.

Performance Rating — metrics and formulas

The rating combines three conceptual areas: Growth & Efficiency (max 80 points), Resilience (max 20 points), and Hard Penalties.

Terminology and helper calculations
- precise_years: computed from the actual number of days available in the window divided by 365.25.
- start_price / end_price: price at window start and end.
- CAGR (annualized return): (end_price / start_price) ** (1 / precise_years) - 1
- Daily returns: pct_change() on the price series; volatility = std(daily_returns) * sqrt(252)
- Sharpe ratio (approx): (CAGR - 0.02) / volatility  (uses 2% as a rough risk-free rate)
- Monthly returns: resample('ME').last().pct_change(); worst_month = minimum monthly return
- Max underwater days: the longest consecutive run of trading days where price remained below the window's start price

1) Growth & Efficiency (Max 80 points)
- 5Y Sharpe contribution: s5y_score = clip(5y_sharpe * 28, 0, 35)
  - Rationale: Sharpe of ~1.25 gives ~35 points (elite).
- 5Y CAGR contribution: c5y_score = clip(5y_cagr * 166, 0, 25)
  - Rationale: 15% CAGR ~ 25 points.
- 1Y Sharpe contribution: s1y_score = clip(1y_sharpe * 10, 0, 10)
- 1Y CAGR contribution: c1y_score = clip(1y_cagr * 50, 0, 10)

Base score = s5y_score + c5y_score + s1y_score + c1y_score  (range 0–80)

2) Resilience (Max 20 points)
- Start with 20 points, then deduct for bad behavior observed in the 5-year window.
- Time underwater penalty (stagnation):
  - If max underwater streak > 60 days: deduct 10 points
  - Else if > 30 days: deduct 5 points
- Tail risk (worst month): if worst_month < -10% then
  - tail_penalty = abs(worst_month + 0.10) * 50, capped at 10 points
  - Example: -25% worst month => abs(-0.25 + 0.10) * 50 = 7.5 points deducted

3) Hard penalties and final aggregation
- final_score = base_score + max(resilience_points, 0)
- Capital erosion penalty: if the 5-year window ended below the 5-year start price (i.e., you haven't broken even), final_score *= 0.5
- final_score is then clipped to the [0, 100] range.

Edge conditions and notes
- If volatility is zero (no price movement), Sharpe is set to 0 to avoid division by zero.
- If monthly returns data is empty (e.g., very short window), worst_month defaults to 0.
- If a requested window (1Y or 5Y) doesn't have enough historical data, the code may return None for that window and the file may be skipped.

Output fields (a row in `performance_results.csv`)
- Ticker: CSV filename stem (e.g., `0EMU.DE`)
- Rating: composite score (0–100)
- Cost_Start_5Y: starting price at 5Y window (rounded)
- Cost_Start_1Y: starting price at 1Y window (rounded)
- Value_End: final price at the end of 5Y window (rounded)
- Ret_1Y: 1-year return (formatted as percent)
- Ret_5Y: 5-year return (formatted as percent)
- 1Y_CAGR: 1-year CAGR (percent)
- 1Y_Sharpe: 1-year Sharpe (rounded)
- 5Y_CAGR: 5-year CAGR (percent)
- 5Y_Sharpe: 5-year Sharpe (rounded)
- Max_Underwater_5Y: textual days value (e.g., "45 days")
- Worst_Month_Drop: worst monthly drop (percent)
- Instrument, ISIN: those are added when `all_tickers.csv` contains a matching `Mnemonic` (the evaluator removes the `.DE` suffix when matching).

Troubleshooting
- If you see `Error processing <file>: <exception>`, inspect the CSV for malformed rows or missing `Close`/`Date` columns.
- If `performance_results.csv` is empty, confirm `xetra_etf_data/` contains CSVs with sufficient history and `all_tickers.csv` is present.
- To debug a single file, you can import `calculate_performance_rating` from `evaluator.py` in a Python REPL and call it directly:

```python
from evaluator import calculate_performance_rating
print(calculate_performance_rating('xetra_etf_data/0EMU.DE.csv'))
```

This documentation provides a technical overview of the metrics and logic used in the `calculate_performance_rating` function to evaluate ETF performance.

---

# ETF Performance Evaluator Documentation

## 1. Growth Metric: CAGR

**Compound Annual Growth Rate (CAGR)** measures the mean annual growth rate of an investment over a specified period of time longer than one year. Unlike a simple average, it accounts for the effect of compounding.

### Formula

* ****: Starting price (Cost Basis).
* ****: Ending price (Final Value).
* ****: Time in years (calculated using a precise  day factor).

---

## 2. Risk-Adjusted Return: Sharpe Ratio

The **Sharpe Ratio** helps investors understand the return of an investment compared to its risk. It measures the "excess return" per unit of deviation (volatility).

### Formula

* ****: Portfolio Return (CAGR).
* ****: Risk-Free Rate (set at **2.0%** in this model).
* ****: Annualized Standard Deviation of daily returns ().

### Interpretation

* **> 1.0**: Good
* **> 2.0**: High Quality
* **< 0**: The investment performed worse than "safe" government bonds.

---

## 3. Resilience Metrics

To account for "tail risk" and investor psychology, two custom metrics are included:

### Worst Monthly Drop

Calculated by resampling the data to **Month-End (ME)** frequency. This identifies the single worst calendar month performance. This captures "flash crash" risks that annual averages might hide.

### Max Underwater Days

This tracks the longest consecutive streak where the price remained below the initial **Cost Basis**.

* **Purpose:** Measures "Opportunity Cost" and "Dead Money" periods.
* **Threshold:** Streaks longer than **30 days** trigger penalties.

---

## 4. Final Rating Calculation (0-100)

The final rating is a weighted composite score designed to reward consistent, efficient growth while punishing capital erosion.

### A. Base Performance (Max 80 Points)

| Metric | Weight | Logic |
| --- | --- | --- |
| **5Y Sharpe** | 35 pts |  |
| **5Y CAGR** | 25 pts |  |
| **1Y Sharpe** | 10 pts |  |
| **1Y CAGR** | 10 pts |  |

### B. Resilience Bonus/Penalty (Max 20 Points)

* **Stagnation:**  to  points if the asset stayed "underwater" (below start price) for more than 30–60 days.
* **Tail Risk:**  point for every  the worst monthly drop exceeds  (capped at  pts).

### C. Hard Penalties (The "Floor")

* **Capital Erosion:** If the 5-year Final Value is less than the Cost Basis, the **entire score is reduced by 50%**.

---

## 5. Summary Table for Excel

| Column | Description |
| --- | --- |
| **Rating** | The final 0-100 score. |
| **Cost_Basis** | Price of 1 unit at the start of the period. |
| **Final_Value** | Price of 1 unit at the end of the period. |
| **Max_Days_Under** | Longest streak (in days) spent losing money relative to Day 1. |


License & credits
- This project is provided as-is. Attribution and license text can be added here.

