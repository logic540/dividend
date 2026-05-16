import requests
import json
from datetime import datetime, timedelta

session = requests.Session()
session.headers.update({
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/114.0.0.0 Safari/537.36",
    "Accept": "*/*",
    "Referer": "https://www.eastmoney.com/",
})

for code in ["601318", "600036"]:
    print(f"=== {code} 近一年分红记录 ===")
    url = "https://datacenter-web.eastmoney.com/api/data/v1/get"
    params = {
        "sortColumns": "REPORT_DATE",
        "sortTypes": "-1",
        "pageSize": "500",
        "pageNumber": "1",
        "reportName": "RPT_SHAREBONUS_DET",
        "columns": "ALL",
        "source": "WEB",
        "client": "WEB",
        "filter": f'(SECURITY_CODE="{code}")',
    }
    r = session.get(url, params=params, timeout=15)
    data = r.json()
    items = data.get("result", {}).get("data", [])

    one_year_ago = datetime.now() - timedelta(days=365)
    for item in items:
        ex_date_str = item.get("EX_DIVIDEND_DATE", "")
        if not ex_date_str:
            continue
        ex_date = datetime.strptime(str(ex_date_str)[:10], "%Y-%m-%d")
        if ex_date < one_year_ago:
            continue

        print(f"  报告期={item.get('REPORT_DATE', '')[:10]}  "
              f"除权日={str(ex_date_str)[:10]}  "
              f"进度=[{item.get('ASSIGN_PROGRESS', '')}]  "
              f"每10股派息={item.get('PRETAX_BONUS_RMB', 'None')}  "
              f"描述={item.get('IMPL_PLAN_PROFILE', '')}")
    print()
