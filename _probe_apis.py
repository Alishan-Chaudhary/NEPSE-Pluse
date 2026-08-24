import json
import sqlite3

import requests

headers = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Referer": "https://www.nepalipaisa.com/",
}

urls = [
    "https://www.nepalipaisa.com/api/GetStockLive",
    "https://www.nepalipaisa.com/api/GetStocks",
    "https://www.nepalipaisa.com/api/GetCompanies",
    "https://www.nepalipaisa.com/api/GetIndexLive",
    "https://www.nepalipaisa.com/api/GetMarketSummary",
    "https://www.nepalipaisa.com/api/GetStockHistory?stockSymbol=NABIL",
    "https://www.nepalipaisa.com/History.aspx?stockSymbol=NABIL",
    "https://merolagani.com/handlers/webrequesthandler.ashx?type=get_company_graph&symbol=NABIL",
    "https://merolagani.com/handlers/AutoCompleteHandler.ashx?type=1",
]

for u in urls:
    try:
        r = requests.get(u, headers=headers, timeout=25)
        text = r.text
        print("=" * 80)
        print(u, r.status_code, len(text), r.headers.get("content-type"))
        if "json" in (r.headers.get("content-type") or "") or text[:1] in "{[":
            data = r.json()
            if isinstance(data, dict):
                print("keys", list(data.keys())[:20])
                result = data.get("result") or data.get("data") or data
                if isinstance(result, dict):
                    print("result keys", list(result.keys())[:30])
                    for k, v in result.items():
                        if isinstance(v, list):
                            print(" list", k, "len", len(v), "sample", str(v[0])[:300] if v else None)
                elif isinstance(result, list):
                    print("list len", len(result), "sample", str(result[0])[:400] if result else None)
            elif isinstance(data, list):
                print("list len", len(data), "sample", str(data[0])[:400] if data else None)
        else:
            print(text[:300].replace("\n", " "))
    except Exception as e:
        print("FAIL", u, type(e).__name__, e)

conn = sqlite3.connect("nepse.db")
print("DB symbols", conn.execute("select count(*) from symbol_directory").fetchone())
print("DB snapshots", conn.execute("select count(*) from snapshots").fetchone())
print("sources", conn.execute("select source, count(*) from snapshots group by source").fetchall())
print("NABIL", conn.execute("select price,source,ts from snapshots where symbol='NABIL' order by ts desc limit 3").fetchall())
print("INDEX", conn.execute("select price,source,ts from snapshots where symbol='NEPSE_INDEX' order by ts desc limit 3").fetchall())
print("dir sample", conn.execute("select symbol from symbol_directory order by symbol").fetchall()[:40])
