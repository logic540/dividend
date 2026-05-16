import json
import smtplib
import schedule
import time
import logging
import re
import requests
import base64
from io import BytesIO
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.utils import formataddr
from email.header import Header
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional, Tuple, List, Dict

import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.ticker as ticker

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).parent
STOCKS_FILE = BASE_DIR / "stocks.json"
CONFIG_FILE = BASE_DIR / "config.json"

MAX_RETRIES = 3
RETRY_DELAY = 5

session = requests.Session()
session.headers.update({
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                  "AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/114.0.0.0 Safari/537.36",
    "Accept": "*/*",
})

eastmoney_session = requests.Session()
eastmoney_session.headers.update({
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                  "AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/114.0.0.0 Safari/537.36",
    "Accept": "*/*",
    "Referer": "https://www.eastmoney.com/",
})


def load_stocks() -> list:
    with open(STOCKS_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def load_config() -> dict:
    with open(CONFIG_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def _get_tencent_code(code: str) -> str:
    if code.startswith(("6", "9")):
        return f"sh{code}"
    return f"sz{code}"


def _get_market(code: str) -> int:
    return 1 if code.startswith(("6", "9")) else 0


def get_stock_prices(codes: List[str]) -> Dict[str, Optional[float]]:
    prices = {}

    tencent_codes = [_get_tencent_code(c) for c in codes]
    url = f"https://qt.gtimg.cn/q={','.join(tencent_codes)}"

    try:
        resp = session.get(url, timeout=15)
        resp.encoding = "gbk"
        text = resp.text
        for line in text.strip().split(";"):
            line = line.strip()
            if not line or "=" not in line:
                continue
            parts = line.split("=", 1)
            if len(parts) < 2 or not parts[1].strip('"'):
                continue
            fields = parts[1].strip('"').split("~")
            if len(fields) > 3 and fields[3]:
                code = fields[2]
                try:
                    price = float(fields[3])
                    prices[code] = price
                    logger.info(f"  {code} 腾讯行情价格: {price:.2f}")
                except (ValueError, IndexError):
                    pass
    except Exception as e:
        logger.warning(f"腾讯行情获取失败: {e}")

    missing = [c for c in codes if c not in prices]
    if missing:
        logger.info(f"以下股票需从东方财富获取: {missing}")
        prices.update(get_stock_prices_em(missing))

    missing = [c for c in codes if c not in prices]
    if missing:
        logger.info(f"以下股票需逐只获取: {missing}")
        for code in missing:
            p = get_stock_price_hist(code)
            if p is not None:
                prices[code] = p
            time.sleep(0.5)

    return prices


def get_stock_prices_em(codes: List[str]) -> Dict[str, Optional[float]]:
    prices = {}
    secids = [f"{_get_market(c)}.{c}" for c in codes]

    url = "https://push2.eastmoney.com/api/qt/ulist.np/get"
    params = {
        "fltt": "2",
        "fields": "f2,f3,f4,f12,f14",
        "secids": ",".join(secids),
    }

    try:
        resp = eastmoney_session.get(url, params=params, timeout=15)
        data = resp.json()
        if data.get("data") and data["data"].get("diff"):
            for item in data["data"]["diff"]:
                code = str(item.get("f12", ""))
                price = item.get("f2", "-")
                if code and price != "-":
                    prices[code] = float(price)
                    logger.info(f"  {code} 东方财富实时价格: {float(price):.2f}")
    except Exception as e:
        logger.warning(f"东方财富批量行情失败: {e}")

    return prices


def get_stock_price_hist(code: str) -> Optional[float]:
    url = "https://push2.eastmoney.com/api/qt/stock/trends2/get"
    params = {
        "fields1": "f1,f2,f3,f4,f5,f6,f7,f8,f9,f10,f11,f12,f13",
        "fields2": "f51,f52,f53,f54,f55,f56,f57,f58",
        "ut": "7eea3edcaed734bea9cbfc24409ed989",
        "secid": f"{_get_market(code)}.{code}",
        "ndays": "1",
    }

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            resp = eastmoney_session.get(url, params=params, timeout=15)
            data = resp.json()
            trends = data.get("data", {}).get("trends", [])
            if trends:
                last_line = trends[-1].split(",")
                price = float(last_line[2])
                logger.info(f"  {code} 分时最新价: {price:.2f}")
                return price

            url2 = "https://push2his.eastmoney.com/api/qt/stock/kline/get"
            params2 = {
                "fields1": "f1,f2,f3,f4,f5,f6",
                "fields2": "f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61",
                "ut": "7eea3edcaed734bea9cbfc24409ed989",
                "klt": "101",
                "fqt": "1",
                "secid": f"{_get_market(code)}.{code}",
                "beg": (datetime.now() - timedelta(days=10)).strftime("%Y%m%d"),
                "end": datetime.now().strftime("%Y%m%d"),
            }
            resp2 = eastmoney_session.get(url2, params=params2, timeout=15)
            data2 = resp2.json()
            klines = data2.get("data", {}).get("klines", [])
            if klines:
                last_line = klines[-1].split(",")
                price = float(last_line[2])
                logger.info(f"  {code} 历史收盘价: {price:.2f}")
                return price

            logger.warning(f"未找到股票 {code} 的行情")
            return None
        except Exception as e:
            if attempt < MAX_RETRIES:
                logger.warning(f"获取 {code} 行情第{attempt}次失败，{RETRY_DELAY}秒后重试: {e}")
                time.sleep(RETRY_DELAY)
            else:
                logger.error(f"获取 {code} 行情失败: {e}")
                return None


def get_dividend_data(code: str) -> List[Dict]:
    url = "https://datacenter-web.eastmoney.com/api/data/v1/get"
    params = {
        "sortColumns": "REPORT_DATE",
        "sortTypes": "-1",
        "pageSize": "500",
        "pageNumber": "1",
        "reportName": "RPT_SHAREBONUS_DET",
        "columns": "ALL",
        "quoteColumns": "",
        "source": "WEB",
        "client": "WEB",
        "filter": f'(SECURITY_CODE="{code}")',
    }

    all_data = []
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            resp = eastmoney_session.get(url, params=params, timeout=15)
            data = resp.json()
            result = data.get("result", {})
            if not result or not result.get("data"):
                logger.warning(f"未找到股票 {code} 的分红数据")
                return []

            total_pages = int(result.get("pages", 1))
            all_data.extend(result["data"])

            for page in range(2, total_pages + 1):
                params["pageNumber"] = str(page)
                resp = eastmoney_session.get(url, params=params, timeout=15)
                data = resp.json()
                page_data = data.get("result", {}).get("data", [])
                all_data.extend(page_data)

            return all_data
        except Exception as e:
            if attempt < MAX_RETRIES:
                logger.warning(f"获取 {code} 分红数据第{attempt}次失败，{RETRY_DELAY}秒后重试: {e}")
                time.sleep(RETRY_DELAY)
            else:
                logger.error(f"获取 {code} 分红数据失败: {e}")
                return []


def get_bond_yield_10y() -> Optional[float]:
    url = "https://datacenter.eastmoney.com/api/data/get"
    params = {
        "type": "RPTA_WEB_TREASURYYIELD",
        "sty": "ALL",
        "st": "SOLAR_DATE",
        "sr": "-1",
        "token": "894050c76af8597a853f5b408b759f5d",
        "p": "1",
        "ps": "5",
        "pageNo": "1",
        "pageNum": "1",
    }
    try:
        resp = eastmoney_session.get(url, params=params, timeout=15)
        data = resp.json()
        items = data.get("result", {}).get("data", [])
        if items:
            yield_10y = items[0].get("EMM00166466", None)
            if yield_10y is not None:
                yield_10y = float(yield_10y)
                logger.info(f"  10年期国债收益率(eastmoney): {yield_10y:.4f}%")
                return yield_10y
    except Exception as e:
        logger.warning(f"东方财富国债收益率获取失败: {e}")

    url2 = "https://datacenter-web.eastmoney.com/api/data/v1/get"
    params2 = {
        "reportName": "RPTA_WEB_TREASURYYIELD",
        "columns": "ALL",
        "source": "WEB",
        "client": "WEB",
        "pageSize": "5",
        "pageNumber": "1",
        "sortColumns": "SOLAR_DATE",
        "sortTypes": "-1",
    }
    try:
        resp2 = eastmoney_session.get(url2, params=params2, timeout=15)
        data2 = resp2.json()
        items2 = data2.get("result", {}).get("data", [])
        if items2:
            yield_10y = items2[0].get("EMM00166466", None)
            if yield_10y is not None:
                yield_10y = float(yield_10y)
                logger.info(f"  10年期国债收益率(datacenter-web): {yield_10y:.4f}%")
                return yield_10y
    except Exception as e:
        logger.warning(f"datacenter-web国债收益率获取失败: {e}")

    try:
        today = datetime.now().strftime("%Y-%m-%d")
        start = (datetime.now() - timedelta(days=7)).strftime("%Y-%m-%d")
        url3 = "https://yield.chinabond.com.cn/cbweb-pbc-web/pbc/historyQuery"
        params3 = {
            "startDate": start,
            "endDate": today,
            "gjqx": "0",
            "qxId": "ycqx",
            "locale": "cn_ZH",
        }
        resp3 = session.get(url3, params=params3, timeout=15)
        text = resp3.text.replace("&nbsp", "")
        from io import StringIO
        dfs = pd.read_html(StringIO(text), header=0)
        if len(dfs) > 1 and "10年" in dfs[1].columns:
            df = dfs[1]
            df["10年"] = pd.to_numeric(df["10年"], errors="coerce")
            val = df["10年"].dropna().iloc[-1]
            logger.info(f"  10年期国债收益率(chinabond): {val:.4f}%")
            return float(val)
    except Exception as e:
        logger.warning(f"中国债券信息网国债收益率获取失败: {e}")

    return None


def _is_annual(report_date_str: str) -> bool:
    return report_date_str.endswith("-12-31")


def _is_interim(report_date_str: str) -> bool:
    return report_date_str.endswith("-06-30")


def _is_any_report(date_str: str) -> bool:
    return True


def calc_dividend_yield(stock_obj: dict, price: float) -> Tuple[float, float, List[Dict]]:
    code = stock_obj["code"]
    manual_config = stock_obj.get("manual_dividend")

    raw_data = get_dividend_data(code)
    one_year_ago = datetime.now() - timedelta(days=450)
    first_div = None
    second_div = None
    dividend_details = []
    first_div_type = None

    if raw_data:
        for item in raw_data:
            pretax_bonus = item.get("PRETAX_BONUS_RMB", None)
            if pretax_bonus is None or float(pretax_bonus) <= 0:
                continue

            report_date = str(item.get("REPORT_DATE", ""))[:10]
            cash_per_share = float(pretax_bonus) / 10.0
            ex_date_str = item.get("EX_DIVIDEND_DATE", "")
            board_date_str = item.get("BOARD_PLAN_DATE", "")
            progress = item.get("ASSIGN_PROGRESS", "")
            desc = item.get("IMPL_PLAN_PROFILE", "")

            date_to_check = None
            if ex_date_str:
                try:
                    date_to_check = pd.to_datetime(ex_date_str)
                except Exception:
                    pass
            if date_to_check is None and board_date_str:
                try:
                    date_to_check = pd.to_datetime(board_date_str)
                except Exception:
                    pass

            if date_to_check and date_to_check < one_year_ago:
                continue

            ex_date = str(ex_date_str)[:10] if ex_date_str else ""

            if _is_annual(report_date):
                if first_div is None:
                    first_div = cash_per_share
                    first_div_type = "annual"
                    dividend_details.append({
                        "report_period": report_date,
                        "ex_date": ex_date,
                        "cash_per_share": cash_per_share,
                        "desc": desc,
                        "progress": progress,
                        "type": "年报",
                    })
                elif first_div_type != "annual":
                    if second_div is None:
                        second_div = cash_per_share
                        dividend_details.append({
                            "report_period": report_date,
                            "ex_date": ex_date,
                            "cash_per_share": cash_per_share,
                            "desc": desc,
                            "progress": progress,
                            "type": "年报",
                        })
            else:
                if first_div is None:
                    first_div = cash_per_share
                    first_div_type = "other"
                    div_type = "中报" if _is_interim(report_date) else "其他分红"
                    dividend_details.append({
                        "report_period": report_date,
                        "ex_date": ex_date,
                        "cash_per_share": cash_per_share,
                        "desc": desc,
                        "progress": progress,
                        "type": div_type,
                    })
                elif second_div is None:
                    second_div = cash_per_share
                    div_type = "中报" if _is_interim(report_date) else "其他分红"
                    dividend_details.append({
                        "report_period": report_date,
                        "ex_date": ex_date,
                        "cash_per_share": cash_per_share,
                        "desc": desc,
                        "progress": progress,
                        "type": div_type,
                    })

            if first_div is not None and second_div is not None:
                break

    if manual_config:
        manual_cash = manual_config.get("cash_per_share", 0.0)
        manual_type = manual_config.get("type", "")
        logger.info(f"  {code} 有手动配置分红: {manual_cash} ({manual_type})")

        if manual_cash > 0:
            replaced = False
            for i, d in enumerate(dividend_details):
                if "年报" in manual_type and d["type"] == "年报":
                    dividend_details[i] = {
                        "report_period": manual_config.get("report_period", d["report_period"]),
                        "ex_date": manual_config.get("ex_date", d["ex_date"]),
                        "cash_per_share": manual_cash,
                        "desc": manual_config.get("desc", d["desc"]),
                        "progress": "手动配置",
                        "type": manual_type,
                    }
                    if first_div_type == "annual":
                        first_div = manual_cash
                    else:
                        second_div = manual_cash
                    replaced = True
                    logger.info(f"  {code} 已手动替换年报分红")
                    break

            if not replaced:
                dividend_details.append({
                    "report_period": manual_config.get("report_period", ""),
                    "ex_date": "",
                    "cash_per_share": manual_cash,
                    "desc": manual_config.get("desc", ""),
                    "progress": "手动配置",
                    "type": manual_type,
                })
                if first_div is None:
                    first_div = manual_cash
                else:
                    second_div = (second_div or 0.0) + manual_cash
                logger.info(f"  {code} 已追加手动配置分红")

    total_dividend = (first_div or 0.0) + (second_div or 0.0)
    dividend_yield = (total_dividend / price * 100) if price > 0 else 0.0
    return dividend_yield, total_dividend, dividend_details


def create_rank_chart(results: List[Dict], bond_yield_10y: Optional[float] = None) -> str:
    sorted_results = sorted([r for r in results if r["price"] > 0], key=lambda x: x["dividend_yield"], reverse=True)
    if not sorted_results:
        return ""

    names = [f"{r['name']}({r['code']})" for r in sorted_results]
    yields = [r["dividend_yield"] for r in sorted_results]

    plt.rcParams['font.sans-serif'] = ['SimHei', 'Microsoft YaHei', 'DejaVu Sans']
    plt.rcParams['axes.unicode_minus'] = False

    fig, ax = plt.subplots(figsize=(12, max(6, len(names) * 0.5)))
    bars = ax.barh(range(len(names)), yields, color='#3498db', height=0.7)

    for i, (bar, y_val) in enumerate(zip(bars, yields)):
        width = bar.get_width()
        label_y = bar.get_y() + bar.get_height() / 2
        ax.text(width + 0.05, label_y, f'{y_val:.2f}%', va='center', fontsize=10)

    ax.set_yticks(range(len(names)))
    ax.set_yticklabels(names, fontsize=10)
    ax.invert_yaxis()
    ax.set_xlabel('股息率 (%)', fontsize=12)
    ax.set_title('股息率排名', fontsize=14, fontweight='bold')
    ax.grid(axis='x', linestyle='--', alpha=0.7)

    if bond_yield_10y:
        triple = bond_yield_10y * 3
        ax.axvline(x=triple, color='red', linestyle='--', linewidth=2, label=f'3倍国债({triple:.2f}%)')
        ax.axvline(x=bond_yield_10y, color='orange', linestyle='--', linewidth=1.5, label=f'国债基准({bond_yield_10y:.2f}%)')
        ax.legend(loc='lower right')

    plt.xlim(0, max(yields) * 1.15 if max(yields) > 0 else 10)
    plt.tight_layout()

    buffer = BytesIO()
    plt.savefig(buffer, format='png', dpi=150, bbox_inches='tight')
    buffer.seek(0)
    img_str = base64.b64encode(buffer.read()).decode('utf-8')
    plt.close()
    return f"data:image/png;base64,{img_str}"


def create_table_image(results: List[Dict], bond_yield_10y: Optional[float] = None) -> str:
    valid_results = [r for r in results if r["price"] > 0]
    if not valid_results:
        return ""

    sorted_results = sorted(valid_results, key=lambda x: x["dividend_yield"], reverse=True)

    plt.rcParams['font.sans-serif'] = ['SimHei', 'Microsoft YaHei', 'DejaVu Sans']
    plt.rcParams['axes.unicode_minus'] = False

    col_names = ['股票名称', '股票代码', '最新价', '每股分红', '股息率']
    cell_data = []
    cell_colors = []

    triple_yield = bond_yield_10y * 3 if bond_yield_10y else None

    for r in sorted_results:
        row = [
            r['name'],
            r['code'],
            f"{r['price']:.2f}",
            f"{r['total_dividend']:.4f}",
            f"{r['dividend_yield']:.2f}%"
        ]
        cell_data.append(row)

        if triple_yield and r['dividend_yield'] >= triple_yield:
            cell_colors.append(['white', 'white', 'white', 'white', '#ffcccc'])
        else:
            cell_colors.append(['white', 'white', 'white', 'white', 'white'])

    fig, ax = plt.subplots(figsize=(10, max(3, len(sorted_results) * 0.5 + 1)))
    ax.axis('tight')
    ax.axis('off')

    table = ax.table(
        cellText=cell_data,
        colLabels=col_names,
        cellColours=cell_colors,
        loc='center',
        cellLoc='center',
        bbox=[0, 0, 1, 1]
    )

    table.auto_set_font_size(False)
    table.set_fontsize(10)
    table.scale(1, 1.5)

    for (i, j), cell in table.get_celld().items():
        if i == 0:
            cell.set_facecolor('#2c3e50')
            cell.get_text().set_color('white')
            cell.set_fontsize(11)

    plt.title('股息率报告明细表', fontsize=14, fontweight='bold', pad=20)
    plt.tight_layout()

    buffer = BytesIO()
    plt.savefig(buffer, format='png', dpi=150, bbox_inches='tight')
    buffer.seek(0)
    img_str = base64.b64encode(buffer.read()).decode('utf-8')
    plt.close()
    return f"data:image/png;base64,{img_str}"


def build_email_html(results: List[Dict], bond_yield_10y: Optional[float] = None) -> str:
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    rank_chart_src = create_rank_chart(results, bond_yield_10y)
    table_img_src = create_table_image(results, bond_yield_10y)

    bond_html = ""
    if bond_yield_10y is not None:
        triple = bond_yield_10y * 3
        bond_html = f"""
        <div style="margin:20px 0;padding:15px;background-color:#f0f7ff;border-radius:8px;border-left:4px solid #2c3e50;">
            <h3 style="margin:0 0 10px 0;color:#2c3e50;">🏦 国债收益率参考</h3>
            <p style="margin:5px 0;font-size:16px;">
                10年期国债收益率：<strong style="color:#2c3e50;">{bond_yield_10y:.4f}%</strong>
            </p>
            <p style="margin:5px 0;font-size:16px;">
                3倍国债收益率：<strong style="color:red;">{triple:.4f}%</strong>
                <span style="color:gray;font-size:12px;">（股息率高于此值即为低估）</span>
            </p>
        </div>
        """

    rows_html = ""
    for r in results:
        detail_lines = ""
        if r["dividend_details"]:
            for d in r["dividend_details"]:
                detail_lines += (
                    f"<li>[{d['type']}] {d['report_period']}  "
                    f"除权日 {d['ex_date']}  {d['desc']}  "
                    f"每股 {d['cash_per_share']:.4f} 元  [{d['progress']}]</li>"
                )
            detail_lines = f"<ul>{detail_lines}</ul>"
        else:
            detail_lines = "<span style='color:gray;'>无分红记录</span>"

        price_str = f"{r['price']:.2f}" if r["price"] > 0 else "获取失败"
        total_div_str = f"{r['total_dividend']:.4f}" if r["price"] > 0 else "-"
        yield_str = f"{r['dividend_yield']:.2f}%" if r["price"] > 0 else "-"

        yield_style = "font-weight:bold;color:red;"
        if bond_yield_10y and r["price"] > 0 and r["dividend_yield"] >= bond_yield_10y * 3:
            yield_style = "font-weight:bold;color:red;background-color:#ffe0e0;padding:2px 6px;border-radius:3px;"

        rows_html += f"""
        <tr>
            <td style="padding:8px;border:1px solid #ddd;text-align:center;">{r['name']}</td>
            <td style="padding:8px;border:1px solid #ddd;text-align:center;">{r['code']}</td>
            <td style="padding:8px;border:1px solid #ddd;text-align:center;">{price_str}</td>
            <td style="padding:8px;border:1px solid #ddd;text-align:center;">{total_div_str}</td>
            <td style="padding:8px;border:1px solid #ddd;text-align:center;{yield_style}">{yield_str}</td>
            <td style="padding:8px;border:1px solid #ddd;">{detail_lines}</td>
        </tr>
        """

    rank_chart_html = ""
    if rank_chart_src:
        rank_chart_html = f"""
        <div style="margin:30px 0;">
            <h3 style="color:#2c3e50;border-bottom:2px solid #3498db;padding-bottom:8px;">📈 股息率排名图</h3>
            <img src="{rank_chart_src}" style="max-width:100%;height:auto;margin-top:15px;border:1px solid #ddd;border-radius:5px;box-shadow:0 2px 8px rgba(0,0,0,0.1);" />
        </div>
        """

    table_img_html = ""
    if table_img_src:
        table_img_html = f"""
        <div style="margin:30px 0;">
            <h3 style="color:#2c3e50;border-bottom:2px solid #3498db;padding-bottom:8px;">📋 股息率明细表图片</h3>
            <img src="{table_img_src}" style="max-width:100%;height:auto;margin-top:15px;border:1px solid #ddd;border-radius:5px;box-shadow:0 2px 8px rgba(0,0,0,0.1);" />
        </div>
        """

    html = f"""
    <html>
    <body style="font-family: 'Microsoft YaHei', Arial, sans-serif; color: #333;">
        <h2 style="color: #2c3e50;">📊 每日股息率报告</h2>
        <p>生成时间：{now_str}</p>
        {bond_html}
        <table style="border-collapse:collapse;width:100%;max-width:900px;">
            <thead>
                <tr style="background-color:#2c3e50;color:white;">
                    <th style="padding:8px;border:1px solid #ddd;">股票名称</th>
                    <th style="padding:8px;border:1px solid #ddd;">股票代码</th>
                    <th style="padding:8px;border:1px solid #ddd;">最新价(元)</th>
                    <th style="padding:8px;border:1px solid #ddd;">每股分红(元)</th>
                    <th style="padding:8px;border:1px solid #ddd;">股息率</th>
                    <th style="padding:8px;border:1px solid #ddd;">分红明细</th>
                </tr>
            </thead>
            <tbody>
                {rows_html}
            </tbody>
        </table>
        {rank_chart_html}
        {table_img_html}
        <p style="color:gray;font-size:12px;margin-top:20px;">
            股息率 = (最近一次年报分红 + 最近一次中报分红) / 当前股价 × 100%
        </p>
    </body>
    </html>
    """
    return html


def is_trading_day() -> bool:
    today = datetime.now()
    if today.weekday() >= 5:
        logger.info("今天是周末，A股休市，跳过任务")
        return False

    try:
        year = today.year
        holidays = {
            "2026-01-01", "2026-01-02", "2026-01-03",
            "2026-01-28", "2026-01-29", "2026-01-30", "2026-02-02", "2026-02-03", "2026-02-04",
            "2026-04-04", "2026-04-05", "2026-04-06",
            "2026-05-01", "2026-05-04", "2026-05-05",
            "2026-06-19", "2026-06-20", "2026-06-21",
            "2026-09-26", "2026-09-27", "2026-09-28",
            "2026-10-01", "2026-10-02", "2026-10-03", "2026-10-04", "2026-10-05", "2026-10-06", "2026-10-07",

            "2025-01-01",
            "2025-01-28", "2025-01-29", "2025-01-30", "2025-01-31", "2025-02-04",
            "2025-04-04", "2025-04-07",
            "2025-05-01", "2025-05-02", "2025-05-05",
            "2025-05-31", "2025-06-02",
            "2025-10-01", "2025-10-02", "2025-10-03", "2025-10-04", "2025-10-05", "2025-10-06", "2025-10-07",
            "2025-10-08",
        }
        today_str = today.strftime("%Y-%m-%d")
        if today_str in holidays:
            logger.info(f"今天[{today_str}]是法定节假日，A股休市，跳过任务")
            return False
    except Exception as e:
        logger.warning(f"节假日判断出错(不影响执行): {e}")

    return True


def send_email(subject: str, html_content: str):
    config = load_config()
    sender = config["sender_email"]
    receiver = config["receiver_email"]

    if isinstance(receiver, list):
        receivers = receiver
    else:
        receivers = [receiver]

    dup_msg = ""
    if sender.lower() in [r.lower() for r in receivers]:
        dup_msg = " [提示: 发件人也在收件人列表中]"

    msg = MIMEMultipart("alternative")
    msg["Subject"] = Header(subject, "utf-8")
    msg["From"] = formataddr((str(Header("股息率报告", "utf-8")), sender))
    msg["To"] = formataddr((str(Header("未公开收件人", "utf-8")), sender))

    msg.attach(MIMEText(html_content, "html", "utf-8"))

    try:
        logger.info(f"准备发送邮件，密送名单: {receivers}{dup_msg}")
        server = smtplib.SMTP_SSL(config["smtp_server"], config["smtp_port"])
        server.login(sender, config["sender_password"])
        server.sendmail(sender, receivers, msg.as_string())
        server.quit()
        logger.info(f"邮件发送成功")
    except Exception as e:
        logger.error(f"邮件发送失败: {e}")


def run_task(force: bool = False):
    if not force and not is_trading_day():
        logger.info("非开盘日，跳过今日任务")
        return

    logger.info("开始执行每日股息率拉取任务...")
    stocks = load_stocks()
    codes = [s["code"] for s in stocks]

    logger.info("第一步: 获取10年期国债收益率...")
    bond_yield_10y = get_bond_yield_10y()

    logger.info("第二步: 获取股价...")
    prices = get_stock_prices(codes)

    results = []
    for stock in stocks:
        code = stock["code"]
        name = stock["name"]
        price = prices.get(code)
        logger.info(f"正在处理: {name}({code}) 价格={price}")

        if price is None:
            results.append({
                "name": name,
                "code": code,
                "price": 0.0,
                "total_dividend": 0.0,
                "dividend_yield": 0.0,
                "dividend_details": [],
            })
            continue

        dividend_yield, total_dividend, dividend_details = calc_dividend_yield(stock, price)

        results.append({
            "name": name,
            "code": code,
            "price": price,
            "total_dividend": total_dividend,
            "dividend_yield": dividend_yield,
            "dividend_details": dividend_details,
        })
        logger.info(f"  价格: {price:.2f}, 每股分红: {total_dividend:.4f}, 股息率: {dividend_yield:.2f}%")

    html = build_email_html(results, bond_yield_10y)
    today = datetime.now().strftime("%Y-%m-%d")

    config = load_config()
    send_email(f"每日股息率报告 - {today}", html)

    wechat_webhook = config.get("wechat_webhook")
    if wechat_webhook:
        send_wechat_work(wechat_webhook, results, bond_yield_10y)

    logger.info("任务执行完成")


def main():
    logger.info("程序启动，设置每天17:00执行任务")
    schedule.every().day.at("17:00").do(run_task)

    logger.info("首次运行，立即执行一次(无论是否开盘)...")
    run_task(force=True)

    while True:
        schedule.run_pending()
        time.sleep(60)


if __name__ == "__main__":
    main()
