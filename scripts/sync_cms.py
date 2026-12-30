#!/usr/bin/env python3
"""
Auto-sync Google Sheets CMS (published CSV) -> Static SEO HTML articles + articles/index.html + sitemap.xml + llms.txt.
Zero external dependencies (Python 3 standard library only).
"""
import csv
import datetime
import glob
import html
import io
import json
import os
import re
import sys
import urllib.parse
import urllib.request

BASE_URL = "https://buy-or-rent-caculator.d19940514.workers.dev"
CSV_URL = "https://docs.google.com/spreadsheets/d/e/2PACX-1vQZIOmNwJSmhdUGl-Rpw_uO3QY5OFrDviRNafTrL6gUFEfU_0fuMbWsifkh8KuZslmulQtyT8B9_h--/pub?gid=0&single=true&output=csv"
CF_BEACON = """<!-- Cloudflare Web Analytics --><script type='module' src='https://static.cloudflareinsights.com/beacon.min.js' data-cf-beacon='{"token": "78d9e3e2d47043ddaff70ddc01194e25"}'></script><!-- End Cloudflare Web Analytics -->"""

FAVICON_TAGS = """  <link rel="icon" href="/favicon.ico" sizes="any" />
  <link rel="icon" type="image/svg+xml" href="/favicon.svg" />
  <link rel="icon" type="image/png" sizes="48x48" href="/favicon-48x48.png" />
  <link rel="icon" type="image/png" sizes="192x192" href="/favicon-192x192.png" />
  <link rel="apple-touch-icon" sizes="180x180" href="/apple-touch-icon.png" />"""

STATIC_CORE_ARTICLES = [
    ("article-01", "01", "政策資格", "2026 青安 3.0 資格與「3+3 階梯利率」完整懶人包：送件前必避開的 5 大退件雷區", "依據財政部國庫署最新貸款原則，一次看懂一般／新婚／育兒額度、縣市總價上限、200 萬所得門檻與 3+3 利率退場表。", "2026-12-30", "5 分鐘", "article_01_qingan_3_guide.html"),
    ("article-02", "02", "壓力測試", "新青安寬限期結束月付暴增 2 倍？3 組台灣真實薪資案例壓力測試", "拆解 2026 新青安 3.0 寬限期期滿與第 7 年補貼退場的雙重月付衝擊，實測台北、新北、高雄三組首購薪資案例，教你用家庭月收 33% 安全線反推安全購屋總價。", "2026-12-04", "6 分鐘", "article_02_grace_period_cliff.html"),
    ("article-03", "03", "租買對決", "雙薪 15 萬買新北 2,200 萬 vs. 租房投 ETF：40 年淨資產實測誰贏？", "以新北新婚雙薪月收 15 萬、總價 2,200 萬與月租 32,000 元為例，用等額現金流機會成本法完整實測 40 年買房與租房投資大盤 ETF 的淨資產差距。", "2026-12-04", "6 分鐘", "article_03_newtaipei_2200w_vs_etf.html"),
    ("article-04", "04", "租買對決", "為什麼試算表上「租房存股」常贏，現實卻是買房的人存到錢？", "從行為財務學拆解買房強迫儲蓄與租房生活膨脹的真相，實測「省下差額實際投入比例」從 100% 降到 50% 時如何改變長期資產勝負。", "2026-12-04", "5 分鐘", "article_04_forced_savings_vs_etf.html"),
    ("article-05", "05", "政策資格", "台北 3,500 萬、新北新竹 2,500 萬上限怎麼算？青安 3.0 鑑價與合約價陷阱解析", "詳解 2026 青安 3.0 縣市房屋總價上限規定：銀行鑑價與買賣合約總價取孰高認定原則、下斡旋前初步鑑價流程，以及超額貸款分層利率計算方式。", "2026-12-04", "5 分鐘", "article_05_city_price_cap_trap.html"),
    ("article-06", "06", "政策資格", "新婚 1,200 萬、育兒 1,500 萬額度怎麼拿？夫妻產權登記與 200 萬所得門檻攻略", "2026 青安 3.0 婚育加碼額度完整申請攻略：結婚 2 年內認定、懷孕必備國健署孕婦健康手冊、夫妻產權掛誰名下才能合法過 200 萬所得門檻一次解析。", "2026-12-04", "6 分鐘", "article_06_marriage_parenting_quota.html"),
    ("article-07", "07", "租買對決", "2026 台灣房市盤整期，預估年房價漲幅該估幾 %？內政部 10 年指數實證分析", "買房 vs. 租房試算中最關鍵也最難填的「預估年房價漲幅」該怎麼抓？本文整理內政部住宅價格指數 2016–2026 實證數據，提供保守、穩健與蛋黃區三段參考基準。", "2026-12-04", "5 分鐘", "article_07_housing_growth_benchmark.html"),
    ("article-08", "08", "看房避雷", "首購族看房 42 項避雷重點與銀行房貸談判話術：簽約前必看自保指南", "整理台灣首購族看屋必查的漏水壁癌、配電箱安培數、2026 成屋現況確認書與貸款解約但書，並附 4 大銀行房貸談判與簽約自保實戰話術。", "2026-12-04", "7 分鐘", "article_08_house_viewing_negotiation.html"),
]


def safe_https(url: str) -> str:
    url = (url or "").strip()
    if not url:
        return ""
    parsed = urllib.parse.urlparse(url)
    return url if parsed.scheme == "https" and parsed.netloc else ""


def is_section_heading(para: str) -> bool:
    s = para.strip()
    return "\n" not in s and len(s) <= 45 and bool(re.match(r"^[一二三四五六七八九十]+、", s))


def render_content_html(content: str) -> str:
    blocks = [p.strip() for p in re.split(r"\r?\n\s*\r?\n", content or "") if p.strip()]
    out = []
    for i, para in enumerate(blocks):
        escaped = html.escape(para)
        if is_section_heading(para):
            extra = " pt-5 border-t border-slate-100" if i > 0 else ""
            out.append(f'        <h2 class="text-lg sm:text-xl font-extrabold text-slate-900 leading-snug{extra}">{escaped}</h2>')
        else:
            out.append(f'        <p class="whitespace-pre-line">{escaped}</p>')
    return "\n".join(out)


def render_cms_article_page(item: dict) -> str:
    title = item["title"]
    summary = item["summary"]
    category = item["category"]
    date = item["date"] or datetime.date.today().isoformat()
    read_time = item["readTime"]
    url = item["url"]
    source_url = safe_https(item.get("sourceUrl", ""))

    e_title = html.escape(title)
    e_summary = html.escape(summary)
    e_category = html.escape(category)
    e_meta = html.escape("・".join(x for x in [date, f"閱讀 {read_time}" if read_time else ""] if x))

    ld_json = json.dumps({
        "@context": "https://schema.org",
        "@type": "Article",
        "headline": title,
        "description": summary,
        "inLanguage": "zh-Hant-TW",
        "datePublished": date,
        "dateModified": date,
        "mainEntityOfPage": url,
        "author": {"@type": "Organization", "name": "2026 新青安 3.0 租買試算器"},
    }, ensure_ascii=False, indent=2)

    source_block = ""
    if source_url:
        e_src = html.escape(source_url)
        source_block = f"""        <div class="mt-8 pt-6 border-t border-slate-200">
          <div class="rounded-xl bg-slate-50 border border-slate-200 p-4 text-xs sm:text-sm text-slate-600 space-y-1">
            <div class="font-bold text-slate-800">官方查核來源</div>
            <a href="{e_src}" target="_blank" rel="noopener noreferrer" class="text-slate-700 underline hover:text-slate-950 break-all inline-block">{e_src}</a>
          </div>
        </div>"""

    body_html = render_content_html(item.get("content", ""))

    return f"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{e_title}｜2026 新青安 3.0 深度攻略專欄</title>
  <link rel="canonical" href="{url}" />
  <meta property="og:url" content="{url}" />
{FAVICON_TAGS}
  <meta name="description" content="{e_summary}" />
  <meta name="robots" content="index, follow" />
  <meta property="og:type" content="article" />
  <meta property="og:locale" content="zh_TW" />
  <meta property="og:title" content="{e_title}" />
  <meta property="og:description" content="{e_summary}" />
  <meta name="twitter:card" content="summary" />
  <meta name="twitter:title" content="{e_title}" />
  <meta name="twitter:description" content="{e_summary}" />
  <script type="application/ld+json">
{ld_json}
  </script>
  <script src="https://cdn.tailwindcss.com/3.4.17"></script>
  <style>
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=Noto+Sans+TC:wght@400;500;700;900&display=swap');
    body {{
      font-family: 'Inter', 'Noto Sans TC', -apple-system, BlinkMacSystemFont, sans-serif;
      background-color: #F8FAFC;
      color: #0F172A;
    }}
  </style>
</head>
<body class="min-h-screen antialiased">
  <header class="bg-slate-900 text-white border-b border-slate-800 sticky top-0 z-30">
    <div class="max-w-5xl mx-auto px-4 sm:px-6 py-4 flex items-center justify-between gap-4">
      <a href="{BASE_URL}/articles/" class="flex items-center gap-2 min-w-0 hover:opacity-90 transition">
        <span class="inline-block w-2 h-2 rounded-full bg-amber-400 shrink-0"></span>
        <span class="text-sm font-extrabold tracking-tight truncate">2026 新青安 3.0 深度攻略專欄</span>
      </a>
      <a href="{BASE_URL}/" class="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-amber-500 hover:bg-amber-400 text-slate-950 text-xs font-bold transition shrink-0">
        <span>返回租買模擬器</span>
        <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M13 7l5 5m0 0l-5 5m5-5H6"/></svg>
      </a>
    </div>
  </header>

  <section class="bg-gradient-to-br from-slate-900 via-slate-800 to-slate-900 text-white border-b border-slate-800">
    <div class="max-w-3xl mx-auto px-4 sm:px-6 py-8 sm:py-12 space-y-4">
      <div class="flex flex-wrap items-center justify-between gap-3">
        <a href="{BASE_URL}/articles/" class="inline-flex items-center gap-1.5 text-xs font-bold text-slate-300 hover:text-amber-300 transition">
          <svg class="w-4 h-4" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M15 19l-7-7 7-7"/></svg>
          <span>返回專欄列表</span>
        </a>
      </div>
      <div class="flex flex-wrap items-center gap-2 text-xs pt-1">
        <span class="px-2.5 py-1 rounded-full bg-amber-500/20 text-amber-300 font-bold">{e_category}</span>
        <span class="text-slate-300">{e_meta}</span>
      </div>
      <h1 class="text-2xl sm:text-3xl font-black tracking-tight leading-snug">{e_title}</h1>
      <p class="text-slate-300 text-sm sm:text-base leading-relaxed">{e_summary}</p>
    </div>
  </section>

  <main class="max-w-3xl mx-auto px-4 sm:px-6 py-8 sm:py-10 space-y-8">
    <article class="bg-white rounded-2xl border border-slate-200 shadow-sm p-6 sm:p-10 space-y-5">
      <div class="space-y-5 text-[15px] sm:text-base text-slate-700 leading-8">
{body_html}
      </div>
{source_block}
    </article>

    <div class="rounded-2xl bg-slate-900 text-white p-6 sm:p-8 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
      <div class="space-y-1">
        <div class="text-xs font-bold text-amber-300 uppercase tracking-wider">搭配免費模擬器實測</div>
        <h2 class="text-lg font-extrabold">把文章裡的條件套進你的真實薪水與房價算一次</h2>
        <p class="text-xs sm:text-sm text-slate-300">免註冊，立即檢核青安 3.0 資格、測出寬限期後月付壓力，並比較買房與租房投 ETF 的長期淨資產差距。</p>
      </div>
      <a href="{BASE_URL}/" class="px-5 py-3 rounded-xl bg-amber-500 hover:bg-amber-400 text-slate-950 font-extrabold text-sm transition shrink-0 self-start sm:self-center">
        開啟租買模擬器 →
      </a>
    </div>

    <div class="flex flex-wrap items-center justify-between gap-3 pt-2 pb-8 border-t border-slate-200">
      <a href="{BASE_URL}/articles/" class="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-xl bg-white border border-slate-300 hover:bg-slate-100 text-slate-800 text-xs sm:text-sm font-bold transition">
        ← 返回全部專欄文章
      </a>
      <span class="text-xs text-slate-400">本專欄內容僅供財務與購屋規劃參考，實際核貸條件依各承辦銀行公告為準。</span>
    </div>
  </main>
  {CF_BEACON}
</body>
</html>
"""


def fetch_csv_text(local_csv: str = "") -> str:
    if local_csv:
        with open(local_csv, "r", encoding="utf-8-sig") as f:
            return f.read()
    req = urllib.request.Request(CSV_URL, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read().decode("utf-8-sig")


def parse_cms_rows(csv_text: str) -> list:
    reader = csv.DictReader(io.StringIO(csv_text))
    items = []
    for row_idx, raw_row in enumerate(reader, start=1):
        row = {(k or "").strip().lower(): (v or "").strip() for k, v in raw_row.items()}
        if row.get("status", "").lower() != "published":
            continue
        title = row.get("title", "")
        if not title:
            continue
        filename = f"cms_{row_idx:02d}.html"
        items.append({
            "id": f"cms-{row_idx}",
            "num": f"{len(STATIC_CORE_ARTICLES) + row_idx:02d}",
            "category": row.get("category") or "最新專欄",
            "title": title,
            "summary": row.get("summary") or "",
            "date": row.get("date") or datetime.date.today().isoformat(),
            "readTime": row.get("read_time") or "4 分鐘",
            "content": row.get("content") or "",
            "sourceUrl": row.get("source_url") or "",
            "status": "published",
            "filename": filename,
            "url": f"{BASE_URL}/articles/{filename}",
        })
    return list(reversed(items))  # Newest first


def build_all(repo_root: str, local_csv: str = ""):
    articles_dir = os.path.join(repo_root, "articles")
    os.makedirs(articles_dir, exist_ok=True)

    csv_text = fetch_csv_text(local_csv)
    cms_items = parse_cms_rows(csv_text)

    # 1. Write static cms_XX.html pages & remove stale unpublished cms_*.html
    expected_files = {item["filename"] for item in cms_items}
    for old_path in glob.glob(os.path.join(articles_dir, "cms_*.html")):
        if os.path.basename(old_path) not in expected_files:
            os.remove(old_path)

    for item in cms_items:
        out_path = os.path.join(articles_dir, item["filename"])
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(render_cms_article_page(item))

    # 2. Build combined article list (newest CMS static pages first, then 8 core articles)
    all_articles = []
    for item in cms_items:
        all_articles.append({
            "id": item["id"],
            "num": item["num"],
            "category": item["category"],
            "title": item["title"],
            "summary": item["summary"],
            "date": item["date"],
            "readTime": item["readTime"],
            "status": "published",
            "url": item["url"],
            "badge": "最新發布",
        })
    for aid, num, cat, title, summary, date, read_time, fn in STATIC_CORE_ARTICLES:
        all_articles.append({
            "id": aid,
            "num": num,
            "category": cat,
            "title": title,
            "summary": summary,
            "date": date,
            "readTime": read_time,
            "status": "published",
            "url": f"{BASE_URL}/articles/{fn}",
            "badge": "深度攻略",
        })

    # 3. Update articles/index.html (HUB_CONFIG, ItemList JSON-LD, and <noscript> static links)
    hub_path = os.path.join(articles_dir, "index.html")
    if os.path.exists(hub_path):
        with open(hub_path, "r", encoding="utf-8") as f:
            hub = f.read()

        hub_cfg = {
            "simulatorUrl": f"{BASE_URL}/",
            "cmsCsvUrl": "",  # Already pre-rendered statically by GitHub Actions
            "articles": all_articles,
        }
        hub = re.sub(
            r"window\.HUB_CONFIG\s*=\s*\{.*?\};",
            "window.HUB_CONFIG = " + json.dumps(hub_cfg, ensure_ascii=False, indent=2) + ";",
            hub, count=1, flags=re.S
        )

        ld_items = [
            {
                "@type": "ListItem",
                "position": i,
                "name": a["title"],
                "url": a["url"],
            }
            for i, a in enumerate(all_articles, start=1)
        ]
        ld_obj = {
            "@context": "https://schema.org",
            "@type": "CollectionPage",
            "name": "2026 新青安 3.0 與買房租房深度攻略專欄",
            "description": "彙整台灣 2026 新青安 3.0 資格門檻、3+3 階梯利率、寬限期壓力測試、買房與租房投 ETF 全期實測與首購看房避雷指南。",
            "inLanguage": "zh-Hant-TW",
            "mainEntity": {"@type": "ItemList", "itemListElement": ld_items},
        }
        hub = re.sub(
            r'<script type="application/ld\+json">.*?</script>',
            '<script type="application/ld+json">\n' + json.dumps(ld_obj, ensure_ascii=False, indent=2) + "\n  </script>",
            hub, count=1, flags=re.S
        )

        noscript_lis = "\n".join(
            f'          <li><a href="{a["url"]}" class="underline text-slate-800">{html.escape(a["title"])}</a></li>'
            for a in all_articles
        )
        noscript_html = f"""<noscript>\n        <ul class="space-y-2 text-sm text-slate-700">\n{noscript_lis}\n        </ul>\n      </noscript>"""
        hub = re.sub(r"<noscript>.*?</noscript>", noscript_html, hub, count=1, flags=re.S)

        with open(hub_path, "w", encoding="utf-8") as f:
            f.write(hub)

    # 4. Regenerate sitemap.xml
    today = datetime.date.today().isoformat()
    sm_entries = [
        (f"{BASE_URL}/", today, "weekly", "1.0"),
        (f"{BASE_URL}/articles/", today, "daily", "0.9"),
    ]
    for a in all_articles:
        sm_entries.append((a["url"], a["date"] or today, "monthly", "0.8"))

    sm_xml_lines = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for loc, lastmod, freq, prio in sm_entries:
        sm_xml_lines.append(
            f"  <url>\n    <loc>{html.escape(loc)}</loc>\n    <lastmod>{html.escape(lastmod)}</lastmod>\n    <changefreq>{freq}</changefreq>\n    <priority>{prio}</priority>\n  </url>"
        )
    sm_xml_lines.append("</urlset>\n")
    with open(os.path.join(repo_root, "sitemap.xml"), "w", encoding="utf-8") as f:
        f.write("\n".join(sm_xml_lines))

    # 5. Update llms.txt article directory
    llms_lines = [
        "# 2026 新青安 3.0 房貸與買房租房試算器",
        "",
        f"> 網站首頁：{BASE_URL}/",
        f"> 專欄總覽：{BASE_URL}/articles/",
        f"> 最後同步日期：{today}",
        "",
        "## 專欄文章清單",
    ]
    for a in all_articles:
        llms_lines.append(f"- [{a['title']}]({a['url']})：{a['summary']}")
    with open(os.path.join(repo_root, "llms.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(llms_lines) + "\n")

    print(f"Synced {len(cms_items)} CMS static pages + {len(STATIC_CORE_ARTICLES)} core articles -> total {len(sm_entries)} sitemap URLs.")


if __name__ == "__main__":
    local_csv_arg = sys.argv[1] if len(sys.argv) > 1 else ""
    build_all(os.getcwd(), local_csv_arg)
