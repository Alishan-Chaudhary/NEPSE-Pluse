import json
import requests

headers = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept": "application/json, text/javascript, */*; q=0.01",
}

# NABIL from live
r = requests.get("https://www.nepalipaisa.com/api/GetStockLive", headers=headers, timeout=25)
stocks = r.json()["result"]["stocks"]
nabil = [s for s in stocks if s["stockSymbol"] == "NABIL"][0]
print("NABIL live", {k: nabil[k] for k in ["stockSymbol","companyName","openingPrice","closingPrice","previousClosing","maxPrice","minPrice","percentChange","volume","asOfDate"]})
print("stock count", len(stocks))
print("zero volume", sum(1 for s in stocks if (s.get("volume") or 0) == 0))

# more nepalipaisa endpoints
candidates = [
    "https://www.nepalipaisa.com/api/GetCompanyList",
    "https://www.nepalipaisa.com/api/GetListedCompanies",
    "https://www.nepalipaisa.com/api/GetStockList",
    "https://www.nepalipaisa.com/api/GetAllStocks",
    "https://www.nepalipaisa.com/api/Company/GetAll",
    "https://www.nepalipaisa.com/api/GetIndices",
    "https://www.nepalipaisa.com/api/GetSectorwiseSummary",
    "https://www.nepalipaisa.com/api/GetGraphData?stockSymbol=NABIL",
    "https://www.nepalipaisa.com/api/GetPriceHistory?symbol=NABIL",
    "https://www.nepalipaisa.com/api/GetCompanyDetails?stockSymbol=NABIL",
    "https://www.nepalipaisa.com/api/GetCompanyDetails?symbol=NABIL",
]
for u in candidates:
    try:
        resp = requests.get(u, headers=headers, timeout=15)
        print(u, resp.status_code, len(resp.content), (resp.headers.get("content-type") or "")[:40], resp.text[:180].replace("\n"," "))
    except Exception as e:
        print("FAIL", u, e)

# merolagani graph date ranges
ml_headers = {**headers, "Referer": "https://merolagani.com/"}
for extra in ["", "&dateRange=12", "&dateRange=24", "&dateRange=60", "&range=5", "&period=max"]:
    u = "https://merolagani.com/handlers/webrequesthandler.ashx?type=get_company_graph&symbol=NABIL" + extra
    resp = requests.get(u, headers=ml_headers, timeout=20)
    try:
        data = resp.json()
        quotes = data.get("quotes") or []
        print("graph", extra or "default", "n", len(quotes), "first", quotes[0]["date"] if quotes else None, "last", quotes[-1]["date"] if quotes else None)
    except Exception as e:
        print("graph fail", extra, resp.status_code, resp.text[:120], e)

# merolagani company list pages
for u in [
    "https://merolagani.com/CompanyList.aspx",
    "https://www.sharesansar.com/company-list",
    "https://www.nepalipaisa.com/Company/List",
]:
    try:
        resp = requests.get(u, headers=headers, timeout=20)
        print("page", u, resp.status_code, len(resp.text))
    except Exception as e:
        print("page fail", u, e)
