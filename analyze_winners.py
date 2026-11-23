import pandas as pd
from datetime import datetime, timedelta

def find_winning_ads(file_path, min_days=30):
    print(f"[*] Processing {file_path} to find ads running for > {min_days} days...")
    
    try:
        df = pd.read_csv(file_path)
    except Exception as e:
        print(f"[!] Error reading file: {e}")
        return

    # Convert delivery_start_time to datetime and make it timezone-naive for comparison
    df['delivery_start_time'] = pd.to_datetime(df['delivery_start_time'], errors='coerce').dt.tz_localize(None)
    
    # Current date for calculation (naive)
    now = datetime.now()
    
    # Filter ads that started more than min_days ago
    winning_ads = df[df['delivery_start_time'] < (now - timedelta(days=min_days))].copy()
    
    # Calculate how many days they've been running
    winning_ads['days_running'] = (now - winning_ads['delivery_start_time']).dt.days
    
    # Sort by days running descending
    winning_ads = winning_ads.sort_values(by='days_running', ascending=False)

    print(f"[+] Found {len(winning_ads)} winning ads (running for {min_days}+ days).")
    
    if not winning_ads.empty:
        # Select key columns for the report
        report_cols = [
            'page_name', 
            'days_running', 
            'creative_title', 
            'creative_body', 
            'creative_image_url', 
            'creative_video_url'
        ]
        # Filter columns that actually exist in the df
        existing_cols = [col for col in report_cols if col in winning_ads.columns]
        
        print("\n--- TOP WINNING ADS REPORT ---")
        print(winning_ads[existing_cols].head(10).to_string(index=False))
        
        # Save to a separate file
        output_file = f"winning_ads_{min_days}d.csv"
        winning_ads.to_csv(output_file, index=False)
        print(f"\n[+] Detailed report saved to {output_file}")
    else:
        print("[!] No winning ads found matching the criteria.")

if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("Usage: python script.py <file_path> [min_days]")
    else:
        path = sys.argv[1]
        days = int(sys.argv[2]) if len(sys.argv) > 2 else 30
        find_winning_ads(path, days)
