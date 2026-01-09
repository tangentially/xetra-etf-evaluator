import os
from pathlib import Path

import numpy as np
import pandas as pd

"""
The following script calculates a Performance Rating (0–100) by combining three metrics:

    CAGR (Annual Return): The average yearly growth.
    Sharpe Ratio: Reward-to-risk ratio (Consistency).
    Max Drawdown: The biggest "crash" the stock experienced (Resilience).
"""

def calculate_performance_rating(csv_path):
    try:
        df = pd.read_csv(csv_path, index_col='Date', parse_dates=True)
        if df.empty or len(df) < 250:
            return None

        close = df['Close']
        ticker = Path(csv_path).stem
        score = 0.0

        def get_stats(data, years):
            end_date = data.index.max()
            target_start_date = end_date - pd.DateOffset(years=years)
            earliest_available = data.index.min()
            actual_start_date = max(target_start_date, earliest_available)

            subset = data.loc[actual_start_date:end_date]
            actual_days = (subset.index.max() - subset.index.min()).days
            precise_years = actual_days / 365.25

            if precise_years < (7 / 365.25):
                return None

            # --- Unit Purchase Calculation ---
            start_price = subset.iloc[0]
            end_price = subset.iloc[-1]

            # Standard Metrics
            cagr = (end_price / start_price) ** (1 / precise_years) - 1
            daily_returns = subset.pct_change(fill_method=None).dropna()
            volatility = daily_returns.std() * np.sqrt(252)
            sharpe = (cagr - 0.02) / volatility if volatility > 0 else 0

            monthly_returns = subset.resample('ME').last().pct_change(fill_method=None).dropna()
            worst_month = monthly_returns.min() if not monthly_returns.empty else 0

            # Underwater logic
            is_below = subset < start_price
            streaks = (is_below != is_below.shift()).cumsum()
            if not is_below[is_below].empty:
                streak_durations = subset[is_below].groupby(streaks[is_below]).apply(
                    lambda x: (x.index.max() - x.index.min()).days
                )
                max_underwater_days = streak_durations.max()
            else:
                max_underwater_days = 0

            return {
                "cagr": cagr,
                "sharpe": sharpe,
                "worst_month": worst_month,
                "max_underwater_days": max_underwater_days,
                "is_negative": end_price < start_price,
                "cost_basis": round(start_price, 2),
                "final_value": round(end_price, 2)
            }

        stats_1y = get_stats(close, 1)
        stats_5y = get_stats(close, 5)

        # --- 1. GROWTH & EFFICIENCY SCORE (Max 80) ---
        # Benchmarks: Sharpe 1.2+ is elite (35pts), CAGR 15%+ is strong (25pts)
        s5y_score = np.clip(stats_5y['sharpe'] * 28, 0, 35)
        c5y_score = np.clip(stats_5y['cagr'] * 166, 0, 25)

        # 1Y Momentum (Simplified blend of Sharpe and CAGR)
        s1y_score = np.clip(stats_1y['sharpe'] * 10, 0, 10)
        c1y_score = np.clip(stats_1y['cagr'] * 50, 0, 10)

        base_score = s5y_score + c5y_score + s1y_score + c1y_score

        # --- 2. RESILIENCE SCORE (Max 20) ---
        # Start with 20 points and deduct for "bad behavior"
        resilience_points = 20

        # Penalty for Stagnation (Time Underwater)
        # Deduct 5 points if spent > 60 days below starting price in 5Y
        if stats_5y['max_underwater_days'] > 60:
            resilience_points -= 10
        elif stats_5y['max_underwater_days'] > 30:
            resilience_points -= 5

        # Penalty for Tail Risk (Worst Month)
        # Deduct based on how far below -10% the worst month went
        if stats_5y['worst_month'] < -0.10:
            tail_penalty = abs(stats_5y['worst_month'] + 0.10) * 50
            resilience_points -= min(tail_penalty, 10)

        # --- 3. HARD PENALTIES (Force Multipliers) ---
        final_score = base_score + max(resilience_points, 0)

        # Capital Erosion: If you haven't even broken even in 5 years, slash score by 50%
        if stats_5y['is_negative']:
            final_score *= 0.5

        # Final Floor/Ceiling
        final_score = np.clip(final_score, 0, 100)

        return {
            "Ticker": ticker,
            "Rating": round(final_score, 1),
            "Cost_Start_5Y": stats_5y['cost_basis'],
            "Cost_Start_1Y": stats_1y['cost_basis'],
            "Value_End": stats_5y['final_value'],
            "Ret_1Y": f"{stats_1y['final_value']/stats_1y['cost_basis']:.1%}",
            "Ret_5Y": f"{stats_5y['final_value']/stats_5y['cost_basis']:.1%}",
            "1Y_CAGR": f"{stats_1y['cagr']:.1%}",
            "1Y_Sharpe": round(stats_1y['sharpe'], 2),
            "5Y_CAGR": f"{stats_5y['cagr']:.1%}",
            "5Y_Sharpe": round(stats_5y['sharpe'], 2),
            "Max_Underwater_5Y": f"{stats_5y['max_underwater_days']} days",
            "Worst_Month_Drop": f"{stats_5y['worst_month']:.1%}"
        }
    except Exception as e:
        print(f"Error processing {csv_path}: {e}")
        return None

def scan_directory(directory):
    results = []
    file_count = 0
    total_files = len([file for file in os.listdir(directory) if file.endswith(".csv")])

    df_tickers = pd.read_csv('all_tickers.csv')  # Load the all_tickers.csv into a DataFrame

    print(f"Starting directory scanning. Total files to process: {total_files}")

    for file in os.listdir(directory):
        if file.endswith(".csv"):
            res = calculate_performance_rating(os.path.join(directory, file))
            if res:
                mnemonic = res["Ticker"].replace('.DE', '')  # Remove ".DE" to get the mnemonic
                row = df_tickers[df_tickers['Mnemonic'] == mnemonic].iloc[0]  # Look up the corresponding row in df_tickers
                if not row.empty:
                    res["Instrument"] = row["Instrument"]
                    res["ISIN"] = row["ISIN"]
                results.append(res)

            file_count += 1
            if file_count % 50 == 0:
                print(f"Processed {file_count} files out of {total_files}")

    # Sort by Rating descending
    report = pd.DataFrame(results).sort_values(by=["Rating", "Ret_5Y"], ascending=False)

    print("Directory scanning complete.")
    return report


if __name__ == "__main__":
    # Show every single column
    pd.set_option('display.max_columns', None)
    # Show every single row (careful with huge datasets!)
    pd.set_option('display.max_rows', None)
    # Show the full content of each cell (don't truncate long strings)
    pd.set_option('display.max_colwidth', None)
    # Prevent the table from wrapping to a new line in the terminal
    pd.set_option('display.width', None)

    results_df = scan_directory("xetra_etf_data")
    results_df.to_csv('performance_results.csv', index=False)
    print(results_df.head(50)) # See your top 10 rated ETFs
