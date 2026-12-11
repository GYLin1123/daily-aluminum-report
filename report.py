#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""每日铝价日报：抓取五项铝价 -> 生成文本日报 + HTML -> 通过 Server酱推送微信。
零第三方依赖，仅用 Python 标准库 + 系统 openssl。"""

import os, re, json, base64, datetime, subprocess, urllib.request, urllib.parse

TZ = datetime.timezone(datetime.timedelta(hours=8))
NOW = datetime.datetime.now(TZ)
DATE = NOW.strftime("%Y-%m-%d")
DATE_CN = f"{NOW.year}年{NOW.month}月{NOW.day}日"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36"

PAY_URL = "https://sctapi.ftqq.com/%s.send"
PAGES = os.environ.get("ALU_PAGES_URL", "https://GYLin1123.github.io/daily-aluminum-report/")


def fetch(url, ref=None, decode="utf-8", timeout=25):
    h = {"User-Agent": UA}
    if ref:
        h["Referer"] = ref
    req = urllib.request.Request(url, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode(decode, "ignore")


def fresh(pub):
    """判断报价是否为当日更新。"""
    if not pub:
        return False
    p = str(pub).strip()
    return p.startswith(DATE.replace("-", "-")) or p in (f"{NOW.month}-{NOW.day}", DATE)


def fmtnum(v):
    if v in ("", None): return ""
    try:
        n = float(v); return str(int(n)) if n == int(n) else str(round(n, 1))
    except: return str(v)


def item(name, low, high, avg, chg, unit, pub, src, freq="日"):
    return dict(name=name, low=fmtnum(low), high=fmtnum(high), avg=fmtnum(avg),
                chg=chg, unit=unit, pub=pub, src=src, is_today=fresh(pub), freq=freq)


def get_nanchu():
    t = fetch("http://www.enanchu.cn/")
    i = t.find("重熔用铝锭")
    seg = t[i:i+1200]
    cells = [re.sub(r"<[^>]+>", "", x).strip() for x in re.findall(r"<td[^>]*>(.*?)</td>", seg, re.S)]
    cells = [c for c in cells if c]
    rng = next((c for c in cells if re.match(r"^\d{4,5}-\d{4,5}$", c)), "")
    pub = next((c for c in cells if re.match(r"^\d{1,2}-\d{1,2}$", c)), "")
    # 涨跌为带符号的小幅变动值（绝对值远小于价格），按原始 class 精准定位
    chg = ""
    cm = re.search(r'class="(?:red|green)"[^>]*>\s*([+-]?\d+)\s*<', t[i:i+1200])
    if cm:
        chg = cm.group(1)
    nums = re.findall(r"\d{4,5}", rng)
    low, high = (nums[0], nums[1]) if len(nums) == 2 else ("", "")
    avg = str(round((int(low)+int(high))/2)) if low and high else ""
    return item("南储华南 A00 铝锭", low, high, avg or (cells[2] if len(cells) > 2 else ""),
                chg, "元/吨", pub, "南储商务网 enanchu.cn")


def get_changjiang():
    raw = fetch("https://www.ccmn.cn/shop/historyData/getCjysAndCjysw?type=cjxh",
                ref="https://www.ccmn.cn/")
    enc = json.loads(raw)["body"]["showPriceList"]
    key = b"ccmnCjysw1455881"
    p = subprocess.run(["openssl", "enc", "-d", "-aes-128-ecb", "-K", key.hex(), "-nosalt"],
                       input=base64.b64decode(enc), capture_output=True)
    arr = json.loads(p.stdout.decode("utf-8", "ignore"))
    a = next((x for x in arr if x.get("productSortName") == "A00铝"), {})
    return item("长江 A00 铝", a.get("minPrice", ""), a.get("maxPrice", ""),
                str(a.get("avgPrice", "")), str(a.get("highsLowsAmount", "")),
                "元/吨", a.get("publishDate", ""), "长江有色网 ccmn.cn")


def get_baotai():
    t = fetch("https://www.baotaigroup.com.cn/index.php/en/index/index.html")
    i = t.find("ADC12")
    seg = t[i:i+800]
    cells = [re.sub(r"<[^>]+>", "", x).strip() for x in re.findall(r"<span[^>]*>(.*?)</span>", seg, re.S)]
    cells = [c for c in cells if c]
    nums = [c for c in cells if re.match(r"^\d{4,5}$", c)]
    # 涨跌在 <em> 标签内，带符号且绝对值小
    em = re.search(r"<em>\s*([+-]?\d+)\s*</em>", seg)
    chg = em.group(1) if em else ""
    pub = next((c for c in cells if re.match(r"^\d{4}-\d{2}-\d{2}$", c)), "")
    low, high = (nums[0], nums[1]) if len(nums) >= 2 else ("", "")
    avg = str(round((int(low)+int(high))/2)) if low and high else ""
    return item("保太 ADC12 铝合金锭", low, high, avg, chg, "元/吨（含税出厂）",
                pub, "保太集团官网 baotaigroup.com.cn")


def get_shfe():
    raw = fetch("https://hq.sinajs.cn/list=nf_AL0", ref="https://finance.sina.com.cn", decode="gb18030")
    s = raw.split('"')[1].split(",")
    if len(s) < 18 or not s[8]:
        return item("沪铝期货主力(连续)", "", "", "", "", "元/吨", "", "新浪财经(未更新)")
    last = float(s[8]); prev = float(s[10]) if s[10] else 0
    chg = round(last - prev) if prev else ""
    return item("沪铝期货主力(连续)", "", "", s[8], chg, "元/吨", s[17], "新浪财经 hq.sinajs.cn")


def get_lme():
    raw = fetch("https://hq.sinajs.cn/list=hf_AHD", ref="https://finance.sina.com.cn", decode="gb18030")
    s = raw.split('"')[1].split(",")
    if len(s) < 14 or not s[0]:
        return item("LME 伦铝(电3)", "", "", "", "", "美元/吨", "", "新浪财经(未更新)")
    last = float(s[0]); prev = float(s[7]) if s[7] else 0
    chg = round(last - prev, 1) if prev else ""
    return item("LME 伦铝(电3)", "", "", s[0], chg, "美元/吨", s[12], "新浪财经 hq.sinajs.cn")


def chg_str(v):
    if v in ("", None): return "—"
    try:
        n = float(v); return f"{'+' if n>0 else ''}{int(n) if n==int(n) else n}"
    except: return str(v)


def num_str(v):
    if v in ("", None): return ""
    try:
        n = float(v); return str(int(n)) if n == int(n) else str(n)
    except: return str(v)


def build_text(items):
    lines = [f"{DATE_CN} 铝价日报", ""]
    stale = [x for x in items if not x["is_today"]]
    if stale:
        lines += ["> 数据更新提示：" + "、".join(x["name"] for x in stale) + "当日未更新，下列为最近一次报价及实际日期。", ""]
    lines += ["一、今日报价", ""]
    lines += ["| 品种 | 报价 | 涨跌 | 数据时点 | 来源 |", "|---|---|---|---|---|"]
    for x in items:
        q = f"{x['avg']} {x['unit']}" + (f"（{x['low']}–{x['high']}）" if x["high"] else "")
        tag = "当日" if x["is_today"] else "未更新"
        dt = f"{x['pub']}（{tag}）" if x["pub"] else f"未更新（{tag}）"
        lines.append(f"| {x['name']} | {q} | {chg_str(x['chg'])} | {dt} | {x['src']} |")
    lines += ["", "二、行情分析", ""]
    spot = items[:3]; fut = items[3:]
    down = sum(1 for x in items if str(x["chg"]).startswith("-"))
    up = sum(1 for x in items if str(x["chg"]).startswith("+"))
    lines.append(f"今日跟踪的 5 项铝价中，{down} 项下跌、{up} 项上涨，整体呈"
                 + ("普跌格局。" if down >= 4 else "涨跌互现。" if down and up else "偏强格局。"))
    a = items[0]; b = items[1]; c = items[3]; d = items[4]
    if a["chg"] and b["chg"]:
        lines.append(f"现货端，南储华南 A00 报 {a['avg']} 元/吨（{chg_str(a['chg'])}），"
                     f"长江 A00 报 {b['avg']} 元/吨（{chg_str(b['chg'])}），两大现货市场同步波动。")
    if c["avg"] and a["avg"]:
        try:
            basis = round(float(a["avg"]) - float(c["avg"]))
            lines.append(f"期货端，沪铝主力报 {c['avg']} 元/吨（{chg_str(c['chg'])}），"
                         f"较南储现货{'升水' if basis<0 else '贴水'} {abs(basis)} 元/吨；"
                         f"LME 伦铝报 {d['avg']} 美元/吨（{chg_str(d['chg'])}），内外盘联动。")
        except: pass
    lines += ["", "说明：以上分析仅基于本期抓取到的报价与价差数据，未纳入 social 库存、供需成本、汇率等实时因子（云端脚本不接入这些数据源），如需完整驱动分析请以人工研判为准。", ""]
    lines += ["三、近期建议（未来 1–2 周）", ""]
    lines += ["- 现货采购：按需分批补库，避免一次性大量囤货；报价尽量绑定当日或缩短有效期。",
              "- 现货出货：关注价格反弹后的分批销售机会，避免在快速下跌阶段集中抛售。",
              "- 期货套保：低价区追空性价比下降，有库存或已签订单的企业可关注反弹后的卖出保值机会，注意控制仓位与保证金。",
              "- 以上为基于价差与趋势的通用参考，不构成具体操作指令，请结合订单与实际风险承受能力判断。", ""]
    lines.append(f"手机版详情：{PAGES}")
    lines.append("")
    lines.append("> **免责声明**：以上内容基于公开数据和量化分析，仅供参考，不构成投资建议。市场有风险，投资需谨慎。任何投资决策应结合个人风险承受能力、资金状况和投资目标独立判断，必要时咨询持牌专业机构。过往表现不预示未来收益。")
    return "\n".join(lines)


def build_html(items, text):
    rows = ""
    for x in items:
        q = f"{x['avg']} {x['unit']}" + (f"<br><span class=sub>{x['low']}–{x['high']}</span>" if x["high"] else "")
        tag = "green" if x["is_today"] else "red"
        label = "当日更新" if x["is_today"] else "未更新"
        dt = f"{x['pub']} <span class='{tag}'>[{label}]</span>" if x["pub"] else f"<span class='{tag}'>[未更新]</span>"
        rows += f"<tr><td>{x['name']}</td><td>{q}</td><td>{chg_str(x['chg'])}</td><td>{dt}</td><td class=sub>{x['src']}</td></tr>"
    analysis = text.split("二、行情分析", 1)[1] if "二、行情分析" in text else text
    analysis = "\n".join(l for l in analysis.splitlines() if "手机版详情" not in l)
    body = "\n".join("  <p>"+re.sub(r'[\*|>#]', '', l).strip()+"</p>" if l.strip() else "  <br>" for l in analysis.splitlines())
    return f"""<!DOCTYPE html><html lang=zh-CN><head><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1">
<title>铝价日报 {DATE_CN}</title><style>
body{{font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;margin:0;background:#f5f6f8;color:#1f2329}}
.wrap{{max-width:760px;margin:auto;padding:16px}}
h1{{font-size:20px;margin:4px 0 16px}}
table{{width:100%;border-collapse:collapse;background:#fff;border-radius:10px;overflow:hidden;font-size:13px}}
th,td{{padding:10px 8px;text-align:left;border-bottom:1px solid #eef0f2;vertical-align:top}}
th{{background:#fafafa;color:#555}}
.sub{{color:#888;font-size:12px}} .green{{color:#1a9d5a}} .red{{color:#d0342c}}
.note{{background:#fff8e6;border-left:3px solid #f5a623;padding:10px 12px;border-radius:6px;font-size:13px;margin-bottom:16px}}
.section{{margin-top:22px}} .section h2{{font-size:16px;border-left:4px solid #2b6cb0;padding-left:8px}}
.foot{{font-size:12px;color:#999;line-height:1.6;margin-top:24px}}
</style></head><body><div class=wrap>
<h1>{DATE_CN} · 铝价日报</h1>
<table><tr><th>品种</th><th>报价</th><th>涨跌</th><th>数据时点</th><th>来源</th></tr>{rows}</table>
<div class="section"><h2>行情分析 & 近期建议</h2>{body}</div>
<div class=foot>数据默认北京时间，自动抓取，仅供查阅。</div>
</div></body></html>"""


def push(sendkey, title, desp):
    data = urllib.parse.urlencode({"title": title, "desp": desp}).encode()
    req = urllib.request.Request(PAY_URL % sendkey, data=data, method="POST")
    with urllib.request.urlopen(req, timeout=25) as r:
        return r.read().decode("utf-8", "ignore")


def main():
    jobs = [
        ("南储华南", get_nanchu), ("长江", get_changjiang), ("保太ADC12", get_baotai),
        ("沪铝期货", get_shfe), ("LME伦铝", get_lme),
    ]
    items = []
    for name, fn in jobs:
        try:
            items.append(fn())
        except Exception as e:
            items.append(item(name, "", "", "", "", "—", "", f"暂未获取（{type(e).__name__}）"))
    text = build_text(items)
    html = build_html(items, text)
    out = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(out, "index.html"), "w", encoding="utf-8") as f:
        f.write(html)
    print(text)
    key = os.environ.get("SCT_KEY", "").strip()
    if key:
        try:
            print("\n[PUSH]", push(key, f"{DATE_CN} 铝价日报", text)[:300])
        except Exception as e:
            print("\n[PUSH ERROR]", repr(e))
    else:
        print("\n[提示] 未配置 SCT_KEY，跳过推送")


if __name__ == "__main__":
    main()
