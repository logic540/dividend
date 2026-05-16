import requests
import json

s = requests.Session()
s.headers.update({"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36", "Accept": "*/*"})

print("=== 腾讯行情 - 10年期国债收益率 ===")
try:
    r = s.get("https://qt.gtimg.cn/q=us10yr,sh000300", timeout=15)
    r.encoding = "gbk"
    for line in r.text.strip().split(";"):
        line = line.strip()
        if not line or "=" not in line:
            continue
        parts = line.split("=", 1)
        key = parts[0]
        val = parts[1].strip('"')
        print(f"  key={key}")
        print(f"  val={val[:200]}")
        print()
except Exception as e:
    print(f"  异常: {e}")

print("=== 东方财富 - 中美国债收益率 ===")
s2 = requests.Session()
s2.headers.update({"User-Agent": "Mozilla/5.0", "Accept": "*/*", "Referer": "https://www.eastmoney.com/"})
try:
    url = "https://datacenter-web.eastmoney.com/api/data/v1/get"
    for report_name in ["RPT_DMSK_FN_BONDCURVE", "RPT_BONDS_CURVE", "RPT_ECONOMY_CN_BOND"]:
        params = {
            "reportName": report_name,
            "columns": "ALL",
            "source": "WEB",
            "client": "WEB",
            "pageSize": "3",
            "pageNumber": "1",
        }
        r = s2.get(url, params=params, timeout=15)
        data = r.json()
        result = data.get("result", {})
        if result and result.get("data"):
            print(f"  {report_name}: 成功! {len(result['data'])} 条")
            print(f"  字段: {list(result['data'][0].keys())}")
            break
        else:
            print(f"  {report_name}: 无数据 code={data.get('code')}")
except Exception as e:
    print(f"  异常: {e}")

print()
print("=== 新浪财经 - 10年期国债收益率 ===")
try:
    r = s.get("https://hq.sinajs.cn/list=n_hb10", timeout=15)
    r.encoding = "gbk"
    print(f"  {r.text[:300]}")
except Exception as e:
    print(f"  异常: {e}")

print()
print("=== 东方财富行情 - 10年期国债ETF(511260) ===")
try:
    url = "https://push2.eastmoney.com/api/qt/stock/get"
    params = {
        "secid": "1.511260",
        "fields": "f43,f44,f45,f46,f47,f57,f58,f170",
        "ut": "7eea3edcaed734bea9cbfc24409ed989",
    }
    r = s2.get(url, params=params, timeout=15)
    data = r.json()
    print(f"  {json.dumps(data, ensure_ascii=False)[:300]}")
except Exception as e:
    print(f"  异常: {e}")
