import json
import requests

headers = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Referer": "https://merolagani.com/",
}

r = requests.get("https://merolagani.com/handlers/webrequesthandler.ashx?type=market_summary", headers=headers, timeout=25)
data = r.json()
print("top keys", data.keys())
for k, v in data.items():
    if isinstance(v, dict):
        print(k, "dict keys", list(v.keys()), "detail len", len(v.get("detail") or []))
        if v.get("detail"):
            print("  sample", v["detail"][0])
    else:
        print(k, v)

# index names
for idx in ["NEPSE", "Nepse", "NEPSE Index", "NEPSEINDEX", "1", "58"]:
    u = f"https://merolagani.com/handlers/webrequesthandler.ashx?type=get_index_graph&index={idx}&dateRange=12"
    resp = requests.get(u, headers=headers, timeout=20)
    try:
        d = resp.json()
        print("index", idx, "name", d.get("name") if isinstance(d, dict) else d, "n", len((d or {}).get("indexData") or []) if isinstance(d, dict) else None)
    except Exception:
        print("index", idx, resp.text[:80])

# nepalipaisa index live full
r = requests.get("https://www.nepalipaisa.com/api/GetIndexLive", headers=headers, timeout=20)
print("index live", json.dumps(r.json(), indent=2)[:2000])
