import os
from pathlib import Path

import numpy as np
import pandas as pd


def calculate_performance_rating(csv_path):
    """
    Analyzes a CSV file to provide performance metrics and a final score.
    Returns a dictionary of results.
    """
    try:
        # 1. Load data
        df = pd.read_csv(csv_path, index_col='Date', parse_dates=True, skiprows=2)
        if df.empty or len(df) < 20:  # Skip if not enough data
            return None

        close = df['Close']
        ticker = Path(csv_path).stem

        def get_stats(data, years):
            days = int(252 * years)
            if len(data) < days:
                return None

            subset = data.tail(days)
            start_price = subset.iloc[0]
            end_price = subset.iloc[-1]

            # Metric: CAGR (Annualized Return)
            cagr = (end_price / start_price) ** (1 / years) - 1

            # Metric: Volatility & Sharpe (Risk-Adjusted Return)
            daily_returns = subset.pct_change().dropna()
            volatility = daily_returns.std() * np.sqrt(252)
            sharpe = (cagr - 0.02) / volatility if volatility > 0 else 0  # 2% risk-free rate

            # Metric: Max Drawdown
            roll_max = subset.cummax()
            drawdown = (subset - roll_max) / roll_max
            max_dd = drawdown.min()

            return {"cagr": cagr, "sharpe": sharpe, "max_dd": max_dd}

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
            "MaxDD_5Y": f"{stats_5y['max_dd']:.1%}" if stats_5y else "N/A"
        }

    except Exception as e:
        print(f"Error processing {csv_path}: {e}")
        return None


def scan_directory(directory):
    results = []
    for file in os.listdir(directory):
        if file.endswith(".csv"):
            res = calculate_performance_rating(os.path.join(directory, file))
            if res:
                results.append(res)

    # Sort by Rating descending
    report = pd.DataFrame(results).sort_values(by="Rating", ascending=False)
    return report



if __name__ == "__main__":
    results_df = scan_directory("xetra_etf_data")
    print(results_df.head(10)) # See your top 10 rated ETFs
