import re
import requests
from html.parser import HTMLParser

headers = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
}

# merolagani company list - extract ticker-like tokens
r = requests.get("https://merolagani.com/CompanyList.aspx", headers=headers, timeout=30)
print("merolagani company list bytes", len(r.text))
# common pattern CompanyDetail.aspx?symbol=XYZ
syms = sorted(set(re.findall(r"symbol=([A-Z0-9]+)", r.text, flags=re.I)))
print("merolagani symbols from href", len(syms), "sample", syms[:15], "...", syms[-10:])

r2 = requests.get("https://www.nepalipaisa.com/Company/List", headers=headers, timeout=30)
print("nepalipaisa company list bytes", len(r2.text))
syms2 = sorted(set(re.findall(r"stockSymbol=([A-Z0-9]+)|symbol=([A-Z0-9]+)|/Company/Detail/([A-Z0-9]+)", r2.text, flags=re.I)))
print("np symbols tuples sample", syms2[:20], "count raw", len(syms2))
flat = sorted({a or b or c for a, b, c in [(x if isinstance(x, tuple) else (x, "", "")) for x in re.findall(r"(?:stockSymbol=|symbol=|/Company/Detail/)([A-Z0-9]+)", r2.text, flags=re.I)]})
print("np flat", len(flat), flat[:20])

r3 = requests.get("https://www.sharesansar.com/company-list", headers=headers, timeout=30)
print("ss company list bytes", len(r3.text))
ss = sorted(set(re.findall(r"/company/([a-z0-9]+)", r3.text, flags=re.I)))
print("ss", len(ss), ss[:15])

# index graph
ml = {**headers, "Referer": "https://merolagani.com/"}
for u in [
    "https://merolagani.com/handlers/webrequesthandler.ashx?type=get_company_graph&symbol=NEPSE&dateRange=60",
    "https://merolagani.com/handlers/webrequesthandler.ashx?type=get_index_graph&index=NEPSE&dateRange=60",
    "https://merolagani.com/handlers/webrequesthandler.ashx?type=market_summary",
]:
    resp = requests.get(u, headers=ml, timeout=20)
    print("idx", u.split("?")[-1][:80], resp.status_code, resp.text[:200].replace("\n"," "))

# peek merolagani company list snippet around first symbol
idx = r.text.lower().find("companydetail")
print("snippet", r.text[idx:idx+400] if idx>=0 else "no companydetail")
