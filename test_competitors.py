"""
Test script for Google Ads Transparency MCP Server to retrieve competitor ad details.
"""
from google_ads_transparency_mcp import GoogleAdsTransparency
import json

def main():
    client = GoogleAdsTransparency()
    competitors = ["nike.com", "adidas.com"]
    
    print("=" * 60)
    print("COMPETITOR AD TRANSPARENCY TEST")
    print("=" * 60)
    
    # 1. Compare advertisers
    print("\n--- Comparing Competitors ---")
    try:
        comparison = client.compare_advertisers(competitors)
        print(json.dumps(comparison, indent=2))
    except Exception as e:
        print(f"Comparison error: {e}")
        
    # 2. Get summaries and ad samples for each competitor
    for domain in competitors:
        print(f"\n--- Summarizing Advertiser: {domain} ---")
        try:
            summary = client.summarize_advertiser(domain, sample=2)
            print(json.dumps(summary, indent=2))
        except Exception as e:
            print(f"Summary error for {domain}: {e}")
            
        print(f"\n--- Getting Ad Details for {domain} ---")
        try:
            ads = client.get_ads(domain, count=2)
            print(json.dumps(ads, indent=2))
        except Exception as e:
            print(f"Get ads error for {domain}: {e}")

if __name__ == "__main__":
    main()
