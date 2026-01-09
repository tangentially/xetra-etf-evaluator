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
    """
    Analyzes a CSV file to provide performance metrics and a final score.
    Returns a dictionary of results.
    """
    try:
        # 1. Load data
        df = pd.read_csv(csv_path, index_col='Date', parse_dates=True)
        if df.empty or len(df) < 250:  # Skip if not enough data
            return None

        close = df['Close']
        ticker = Path(csv_path).stem

        def get_stats(data, years):
            # 1. Determine the available time range
            end_date = data.index.max()
            target_start_date = end_date - pd.DateOffset(years=years)
            earliest_available = data.index.min()

            # "Use as much as possible": If the ticker is younger than 'years',
            # start from its first day.
            actual_start_date = max(target_start_date, earliest_available)

            # 2. Slice the dataframe
            subset = data.loc[actual_start_date:end_date]

            # 3. Calculate actual time delta in years
            # We use 365.25 to account for leap years
            actual_days = (subset.index.max() - subset.index.min()).days
            precise_years = actual_days / 365.25

            # Safety check: avoid division by zero or meaningless 1-day ranges
            if precise_years < (7 / 365.25):  # Minimum 1 week of data
                return None

            start_price = subset.iloc[0]
            end_price = subset.iloc[-1]

            # 4. CAGR Calculation adjusted for precise duration
            cagr = (end_price / start_price) ** (1 / precise_years) - 1

            # 5. Sharpe Ratio (Annualized)
            daily_returns = subset.pct_change().dropna()
            if not daily_returns.empty:
                volatility = daily_returns.std() * np.sqrt(252)
                sharpe = (cagr - 0.02) / volatility if volatility > 0 else 0
            else:
                volatility, sharpe = 0, 0

            # 6. Max Drawdown
            roll_max = subset.cummax()
            drawdown = (subset - roll_max) / roll_max
            max_dd = drawdown.min()

            return {
                "cagr": cagr,
                "sharpe": sharpe,
                "max_dd": max_dd,
                "actual_years": round(precise_years, 2)
            }

        stats_1y = get_stats(close, 1)
        stats_5y = get_stats(close, 5)

        # 2. Rating Logic (0 - 100)
        # We weight: 40% 5y Sharpe, 30% 1y Sharpe, 30% 5y CAGR
        if stats_5y:
            # Normalize metrics to a 0-100 scale
            # (Rough benchmarks: Sharpe > 1.0 is great, CAGR > 12% is strong)
            score = (
                    np.clip(stats_5y['sharpe'] * 35, 0, 40) +  # High Sharpe 5y
                    np.clip(stats_1y['sharpe'] * 25, 0, 30) +  # High Sharpe 1y
                    np.clip(stats_5y['cagr'] * 200, 0, 30)  # High CAGR 5y
            )
        else:
            score = 0  # Not enough history for a full rating

        return {
            "Ticker": ticker,
            "Rating": round(score, 1),
            "Ret_1Y": f"{stats_1y['cagr']:.1%}" if stats_1y else "N/A",
            "Ret_5Y": f"{stats_5y['cagr']:.1%}" if stats_5y else "N/A",
            "Sharpe_5Y": round(stats_5y['sharpe'], 2) if stats_5y else "N/A",
            "MaxDD_5Y": f"{stats_5y['max_dd']:.1%}" if stats_5y else "N/A",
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
    report = pd.DataFrame(results).sort_values(by=["Rating", "Ret_5Y", "Ret_1Y"], ascending=False)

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
    print(results_df.head(50)) # See your top 10 rated ETFs
