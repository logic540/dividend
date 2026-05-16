import requests
import json

s = requests.Session()
s.headers.update({"User-Agent": "Mozilla/5.0", "Accept": "*/*", "Referer": "https://www.eastmoney.com/"})

code = "600795"  # 国电电力
url = "https://datacenter-web.eastmoney.com/api/data/v1/get"
params = {
    "sortColumns": "REPORT_DATE",
    "sortTypes": "-1",
    "pageSize": "20",
    "pageNumber": "1",
    "reportName": "RPT_SHAREBONUS_DET",
    "columns": "ALL",
    "source": "WEB",
    "client": "WEB",
    "filter": f'(SECURITY_CODE="{code}")',
}
r = s.get(url, params=params, timeout=15)
data = r.json()
items = data.get("result", {}).get("data", [])

print(f"=== {code} 国电电力 最新20条分红记录 ===")
for item in items:
    report_date = str(item.get("REPORT_DATE", ""))[:10]
    progress = item.get("ASSIGN_PROGRESS", "")
    cash = item.get("PRETAX_BONUS_RMB", None)
    ex_date = str(item.get("EX_DIVIDEND_DATE", ""))[:10]
    desc = item.get("IMPL_PLAN_PROFILE", "")
    board_date = str(item.get("BOARD_PLAN_DATE", ""))[:10]
    print(f"  {report_date} | {progress:12s} | 每10股派 {cash:>5} | {desc}")
    print(f"           董事会预案日: {board_date}  除权日: {ex_date}")
