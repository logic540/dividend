import requests
import json

session = requests.Session()
session.headers.update({
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/114.0.0.0 Safari/537.36",
    "Accept": "*/*",
    "Referer": "https://www.eastmoney.com/",
})

print("=== 测试1: 实时行情 API ===")
try:
    url = "https://push2.eastmoney.com/api/qt/ulist.np/get"
    params = {
        "fltt": "2",
        "fields": "f2,f3,f4,f12,f14",
        "secids": "1.601318,1.600036",
    }
    r = session.get(url, params=params, timeout=15)
    data = r.json()
    if data.get("data") and data["data"].get("diff"):
        for item in data["data"]["diff"]:
            print(f"  {item.get('f14')}({item.get('f12')}): {item.get('f2')}")
    else:
        print(f"  失败: {data}")
except Exception as e:
    print(f"  异常: {e}")

print()
print("=== 测试2: 历史K线 API ===")
try:
    url = "https://push2his.eastmoney.com/api/qt/stock/kline/get"
    params = {
        "fields1": "f1,f2,f3,f4,f5,f6",
        "fields2": "f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61",
        "ut": "7eea3edcaed734bea9cbfc24409ed989",
        "klt": "101",
        "fqt": "1",
        "secid": "1.601318",
        "beg": "20260506",
        "end": "20260516",
    }
    r = session.get(url, params=params, timeout=15)
    data = r.json()
    klines = data.get("data", {}).get("klines", [])
    if klines:
        print(f"  获取到 {len(klines)} 条K线")
        print(f"  最新: {klines[-1]}")
    else:
        print(f"  失败: {data}")
except Exception as e:
    print(f"  异常: {e}")

print()
print("=== 测试3: 分红数据 API ===")
try:
    url = "https://datacenter-web.eastmoney.com/api/data/v1/get"
    params = {
        "sortColumns": "REPORT_DATE",
        "sortTypes": "-1",
        "pageSize": "5",
        "pageNumber": "1",
        "reportName": "RPT_SHAREBONUS_DET",
        "columns": "ALL",
        "source": "WEB",
        "client": "WEB",
        "filter": '(SECURITY_CODE="601318")',
    }
    r = session.get(url, params=params, timeout=15)
    data = r.json()
    items = data.get("result", {}).get("data", [])
    if items:
        print(f"  获取到 {len(items)} 条分红记录")
        print(f"  字段列表: {list(items[0].keys())}")
        item = items[0]
        for k, v in item.items():
            print(f"    {k}: {v}")
    else:
        print(f"  失败: {data}")
except Exception as e:
    print(f"  异常: {e}")
