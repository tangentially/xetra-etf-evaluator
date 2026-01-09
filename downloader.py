import io
import os
import time
from pathlib import Path

import numpy as np
import pandas as pd
import requests
import yfinance as yf


def get_xetra_master_list():
    # Check if all_tickers.csv already exists
    if os.path.isfile("all_tickers.csv"):
        print("Loading ticker data from existing file...")
        df = pd.read_csv("all_tickers.csv")
    else:
        # New URL as of late 2025
        url = "https://www.cashmarket.deutsche-boerse.com/resource/blob/1528/b52ea43a2edac92e8283d40645d1c076/data/t7-xetr-allTradableInstruments.csv"
        # Essential: Include a User-Agent to avoid the 503 error
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
        }

        try:
            response = requests.get(url, headers=headers, timeout=15)
            response.raise_for_status()  # Check for errors

            # Xetra files usually have 2-3 lines of header/disclaimer text
            # and use ';' as a separator.
            df = pd.read_csv(io.StringIO(response.text), sep=';', skiprows=2)

            df.to_csv("all_tickers.csv")  # Save the data to CSV file for future use
        except requests.exceptions.HTTPError as e:
            print(f"Server error: {e}. The URL might have changed again.")
        except Exception as e:
            print(f"An error occurred: {e}")
            return None

    # Clean up columns (they often have trailing spaces) and return the ticker list
    df.columns = df.columns.str.strip()
    return (df[df['Instrument Type'] == 'ETF']['Mnemonic'] + ".DE").unique().tolist()


def cleanup_failed_downloads(output_dir, min_rows=5):
    """
    Scans the directory and deletes files that are too small or empty.
    Returns a list of 'cleaned' tickers that need to be re-downloaded.
    """
    cleaned_tickers = []
    if not os.path.exists(output_dir):
        return []

    print("Checking for corrupted or incomplete files...")
    for filename in os.listdir(output_dir):
        if filename.endswith(".csv"):
            file_path = os.path.join(output_dir, filename)
            try:
                # Read only the first few rows to check validity
                df_test = pd.read_csv(file_path, nrows=min_rows + 1)

                if len(df_test) < min_rows:
                    print(f"  - File {filename} is too short. Deleting for re-download.")
                    os.remove(file_path)
                    cleaned_tickers.append(filename.replace(".csv", ""))
            except Exception:
                print(f"  - File {filename} is unreadable. Deleting.")
                os.remove(file_path)
                cleaned_tickers.append(filename.replace(".csv", ""))

    return cleaned_tickers


def download_xetra_etfs(output_dir="xetra_etf_data", period="5y"):
    Path(output_dir).mkdir(parents=True, exist_ok=True)

    # 1. Fetch the master list from XETRA
    try:
        all_tickers = get_xetra_master_list()
        if all_tickers is not None:
            print(f"Successfully retrieved {len(all_tickers)} ETFs.")
    except Exception as e:
        print(f"Critical Error: Could not fetch XETRA master list: {e}")
        return

    # 2. Run Cleanup
    # This deletes bad files and identifies them as needing a re-download
    re_download_list = cleanup_failed_downloads(output_dir)

    # 3. Calculate remaining queue
    existing_files = [f.replace(".csv", "") for f in os.listdir(output_dir) if f.endswith(".csv")]
    tickers_to_download = [t for t in all_tickers if t not in existing_files]

    print(f"\n--- Status Report ---")
    print(f"Total ETFs on XETRA: {len(all_tickers)}")
    print(f"Valid files locally: {len(existing_files)}")
    print(f"Tickers to download: {len(tickers_to_download)}")
    print("---------------------\n")

    # 4. Main Download Loop
    for ticker in tickers_to_download:
        try:
            print(f"Fetching {ticker}...", end=" ", flush=True)
            data = yf.download(ticker, period=period, interval="1d", progress=False)

            if not data.empty:
                if isinstance(data.columns, pd.MultiIndex):
                    data.columns = data.columns.droplevel(1)
                data.to_csv(os.path.join(output_dir, f"{ticker}.csv"))
                print("Success.")
            else:
                print("No data on Yahoo (Skipping).")

            time.sleep(0.6)  # Anti-rate-limit delay

        except Exception as e:
            print(f"Error: {e}")
            if "Too Many Requests" in str(e):
                print("Rate limit hit. Terminating session.")
                break
            continue


def calculate_performance_rating(csv_path):
    """
    Analyzes a CSV file to provide performance metrics and a final score.
    Returns a dictionary of results.
    """
    try:
        # 1. Load data
        df = pd.read_csv(csv_path, index_col='Date', parse_dates=True)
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


# Usage
# results_df = scan_directory("xetra_etf_data")
# print(results_df.head(10)) # See your top 10 rated ETFs

if __name__ == "__main__":
    download_xetra_etfs()
