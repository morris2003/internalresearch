"""把週報簡報（.pptx）變成網站上的一期週報。

新增或更新一期（日期取檔名開頭的 8 位數字，例如 20261215投資周報_….pptx）：
    python scripts/build_weekly.py add "C:/…/20261215投資周報_標題.pptx" ^
        --title "標題" --summary "一句話重點" --tags "標籤一,標籤二"
只改了 weekly/<日期>/issue.json 的文字，重新產生頁面與首頁清單：
    python scripts/build_weekly.py build

每一期放在 weekly/<日期>/：
    issue.json        標題、摘要、標籤、每頁的標題與資料來源（可以手動改，改完執行 build）
    index.html        閱讀頁（程式產生，不要手動改；版型在本檔的 PAGE，樣式在 weekly/weekly.css）
    slides/NN.webp    每頁的圖（2400 寬；NN-m.webp 是 1200 寬）
    weekly-<日期>.pdf 下載用的 PDF
首頁 index.html 的 WEEKLY_REPORTS 裡，@weekly-build 兩個記號之間的清單也由這支程式更新。

原始 .pptx 不會放上網站：備忘稿裡可能有內部筆記。備忘稿只會取出「名稱 + 網址」的資料來源，而且只在投影片本身沒有連結時才用。

需要：Windows 上的 WPS Office 或 PowerPoint（轉 PDF，版面才會和簡報一致），以及
    python -m pip install python-pptx pymupdf pillow
"""
import argparse
import datetime
import html
import io
import json
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEEKLY = os.path.join(ROOT, 'weekly')
PORTAL = os.path.join(ROOT, 'index.html')
WIDTHS = {'': 2400, '-m': 1200}
AUTHORS = 'Ralph, Dan, Morris'
E = html.escape


# ---------------------------------------------------------------- 簡報 → PDF、圖、文字

def to_pdf(pptx, pdf):
    """用 WPS（KWPP）或 PowerPoint 另存成 PDF。只開啟暫存的複本，不動原始檔。"""
    ps = r'''
$ErrorActionPreference = 'Stop'
$app = $null
foreach ($id in 'PowerPoint.Application', 'KWPP.Application') { try { $app = New-Object -ComObject $id; break } catch {} }
if (-not $app) { Write-Output 'NOAPP'; exit 2 }
$p = $app.Presentations.Open($env:WK_SRC, -1, 0, 0)
$p.SaveAs($env:WK_DST, 32)
try { $p.Close() } catch {}
try { $app.Quit() } catch {}
'''
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, 'deck.pptx')
        with open(pptx, 'rb') as a, open(src, 'wb') as b:
            b.write(a.read())
        env = dict(os.environ, WK_SRC=src, WK_DST=os.path.abspath(pdf))
        for _ in range(3):                      # WPS 的自動化偶爾會中斷，重試就好
            r = subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-Command', ps], env=env,
                               capture_output=True, text=True, errors='replace')
            if 'NOAPP' in r.stdout:
                sys.exit('找不到 WPS Office 或 PowerPoint，無法把簡報轉成 PDF。')
            if r.returncode == 0 and os.path.exists(pdf) and os.path.getsize(pdf) > 1000:
                return
    sys.exit('轉 PDF 失敗：\n' + r.stderr[-1500:])


def slide_links(shapes):
    """投影片上有超連結的文字：[(文字, 網址)]"""
    out = []
    for s in shapes:
        if s.shape_type == 6:                   # 群組
            out += slide_links(s.shapes)
        elif s.has_text_frame:
            hits = [(r.text, r.hyperlink.address) for p in s.text_frame.paragraphs for r in p.runs if r.hyperlink.address]
            whole = s.click_action.hyperlink.address            # 連結設在整個文字方塊上
            out += hits or ([(s.text_frame.text, whole)] if whole else [])
    return out


def note_links(slide):
    """備忘稿裡「名稱  https://…」這種行：[(名稱, 網址)]；其他文字一律不取"""
    if not slide.has_notes_slide or slide.notes_slide.notes_text_frame is None:
        return []
    out = []
    for line in re.split(r'[\n\v]', slide.notes_slide.notes_text_frame.text):
        m = re.fullmatch(r'\s*([^：:。]{1,40}?)[\s｜　]+(https?://\S+)\s*', line)
        if m:
            out.append((m[1], m[2]))
    return out


def clean(t):
    return re.sub(r'[ \t\u00a0]+', ' ', t).strip()


def page_heads(page):
    """從 PDF 一頁取出：標題（上緣最大的字）、標題下面那行說明、右上角的主題"""
    w, h = page.rect.width, page.rect.height
    lines = []
    for b in page.get_text('dict')['blocks']:
        for ln in b.get('lines', []):
            t = ''.join(s['text'] for s in ln['spans'])
            if t.strip():
                x0, y0, x1, y1 = ln['bbox']
                lines.append({'t': t, 'size': max(s['size'] for s in ln['spans']), 'x': x0, 'x1': x1, 'y': y0, 'y1': y1})
    # 同一行可能被拆成好幾段：依高度合併，由左到右接起來
    rows = []
    for ln in sorted(lines, key=lambda l: (l['y'] + l['y1'], l['x'])):
        mid = (ln['y'] + ln['y1']) / 2
        if rows and abs(rows[-1]['mid'] - mid) < 4 and abs(rows[-1]['size'] - ln['size']) < 1:
            rows[-1]['parts'].append(ln)
        else:
            rows.append({'mid': mid, 'size': ln['size'], 'parts': [ln]})
    for r in rows:
        r['parts'].sort(key=lambda l: l['x'])
        r['t'] = clean(''.join(p['t'] for p in r['parts']))
    top = [r for r in rows if r['mid'] < h * .24]
    head = max(top, key=lambda r: r['size'])
    header = [p['t'] for r in rows if r['mid'] < h * .1 and r is not head for p in r['parts'] if p['x'] > w * .4]
    topic = re.split(r'\bby\b', clean(' '.join(header)))[0].strip()
    below = [r for r in rows if head['mid'] < r['mid'] < head['mid'] + h * .1 and r['parts'][0]['x'] < w * .1
             and r['size'] < head['size'] * .75 and len(r['t']) > 24
             and all(b['x'] - a['x1'] < 20 for a, b in zip(r['parts'], r['parts'][1:]))]      # 中間有大空隙的是表格
    return head['t'], (below[0]['t'] if below else ''), topic


def add(a):
    import pymupdf
    from PIL import Image
    from pptx import Presentation

    m = re.match(r'(\d{4})(\d{2})(\d{2})', os.path.basename(a.pptx))
    date = a.date or (m and '-'.join(m.groups()))
    if not date:
        sys.exit('檔名開頭沒有日期（例如 20261215），請加 --date 2026-12-15')
    d = datetime.date.fromisoformat(date)
    out = os.path.join(WEEKLY, date)
    os.makedirs(os.path.join(out, 'slides'), exist_ok=True)
    old = {}
    if os.path.exists(os.path.join(out, 'issue.json')):
        with open(os.path.join(out, 'issue.json'), encoding='utf-8') as f:
            old = json.load(f)

    raw = os.path.join(tempfile.gettempdir(), 'weekly-raw-%s.pdf' % date)
    if os.path.exists(raw):
        os.remove(raw)
    to_pdf(a.pptx, raw)
    doc, deck = pymupdf.open(raw), Presentation(a.pptx)
    shown = [s for s in deck.slides if s._element.get('show') != '0']
    if len(doc) != len(shown):
        sys.exit('PDF 有 %d 頁，簡報有 %d 頁，對不起來。' % (len(doc), len(shown)))

    for f in os.listdir(os.path.join(out, 'slides')):
        os.remove(os.path.join(out, 'slides', f))
    slides = []
    for i, (page, sl) in enumerate(zip(doc, shown), 1):
        pix = page.get_pixmap(matrix=pymupdf.Matrix(*[WIDTHS[''] * 1.0 / page.rect.width] * 2), alpha=False)
        im = Image.frombytes('RGB', (pix.width, pix.height), pix.samples)
        for tag, w in WIDTHS.items():
            o = im if im.width == w else im.resize((w, round(im.height * w / im.width)), Image.LANCZOS)
            o.save(os.path.join(out, 'slides', '%02d%s.webp' % (i, tag)), quality=86, method=6)
        head, lead, topic = page_heads(page)
        seen, src = set(), []
        for label, url in slide_links(sl.shapes) or note_links(sl):
            label = re.sub(r'^來源\s*[｜|]\s*', '', clean(label))
            if label and url.startswith('http') and url not in seen:
                seen.add(url)
                src.append({'label': label, 'url': url})
        slides.append({'title': head, 'topic': topic, 'lead': lead, 'sources': src,
                       'size': [WIDTHS[''], round(pix.height * WIDTHS[''] / pix.width)]})

    title = a.title or old.get('title') or slides[0]['title']
    doc.set_metadata({'title': '產業週報 %s｜%s' % (date, title), 'author': AUTHORS})
    doc.save(os.path.join(out, 'weekly-%s.pdf' % date), garbage=4, deflate=True)
    doc.close()
    os.remove(raw)
    write_json(os.path.join(out, 'issue.json'), {
        'date': date, 'issue': a.issue or old.get('issue') or 'W%02d' % d.isocalendar()[1], 'title': title,
        'summary': a.summary or old.get('summary', ''),
        'tags': [t.strip() for t in a.tags.split(',') if t.strip()] if a.tags else old.get('tags', []),
        'slides': slides})
    print('%s：%d 頁' % (date, len(slides)))
    build()


# ---------------------------------------------------------------- 頁面與首頁清單

def write(path, text):
    with io.open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(text)


def write_json(path, data):
    write(path, json.dumps(data, ensure_ascii=False, indent=1) + '\n')


def slide_html(s, i):
    w, h = s['size']
    src = ''
    if s['sources']:
        src = ('<details class="src"><summary>資料來源（%d）</summary><ul>%s</ul></details>' % (
            len(s['sources']), ''.join('<li><a href="%s" target="_blank" rel="noopener noreferrer">%s</a></li>'
                                       % (E(x['url']), E(x['label'])) for x in s['sources'])))
    alt = s['title'] + ('。' + s['lead'] if s['lead'] else '')
    return '''    <section class="page" id="p%d" aria-labelledby="h%d">
      <div class="page__head"><span class="page__no">%02d</span><h2 id="h%d">%s</h2></div>%s
      <div class="slide"><button class="slide__btn" type="button" aria-pressed="false" aria-label="放大第 %d 頁"><img src="slides/%02d.webp"
        srcset="slides/%02d-m.webp 1200w, slides/%02d.webp 2400w" sizes="(min-width: 1180px) calc(100vw - 340px), 100vw"
        width="%d" height="%d" alt="%s"%s decoding="async"></button></div>
      %s
    </section>''' % (
        i, i, i, i, E(s['topic'] or s['title']),
        '\n      <p class="tip">點一下投影片可放大，再拖著看</p>' if i == 1 else '', i, i, i, i, w, h, E(alt), '' if i == 1 else ' loading="lazy"', src)


def page_html(x, newer, older):
    def step(o, word, cls):
        return ('<a class="step %s" href="../%s/index.html"><small>%s　%s</small>%s</a>'
                % (cls, o['date'], word, o['date'].replace('-', '/'), E(o['title']))) if o else '<span></span>'
    return PAGE.format(
        title=E(x['title']), summary=E(x['summary']), issue=E(x['issue']), iso=x['date'], date=x['date'].replace('-', '/'),
        authors=E(AUTHORS), n=len(x['slides']), pdf='weekly-%s.pdf' % x['date'],
        toc='\n'.join('        <li><a href="#p%d"><b>%02d</b><span>%s</span></a></li>' % (i, i, E(s['title']))
                      for i, s in enumerate(x['slides'], 1)),
        slides='\n'.join(slide_html(s, i) for i, s in enumerate(x['slides'], 1)),
        older=step(older, '上一期', 'step--old'), newer=step(newer, '下一期', 'step--new'))


def build():
    issues = []
    for d in sorted(os.listdir(WEEKLY), reverse=True):
        p = os.path.join(WEEKLY, d, 'issue.json')
        if os.path.exists(p):
            with open(p, encoding='utf-8') as f:
                issues.append(json.load(f))
    for k, x in enumerate(issues):
        write(os.path.join(WEEKLY, x['date'], 'index.html'),
              page_html(x, issues[k - 1] if k else None, issues[k + 1] if k + 1 < len(issues) else None))

    js = lambda v: "'%s'" % v.replace('\\', '\\\\').replace("'", "\\'").replace('\n', ' ').replace('</', '<\\/')
    rows = ''.join('  { date: %s, issue: %s, title: %s,\n    summary: %s,\n    tags: [%s], url: %s },\n' % (
        js(x['date']), js(x['issue']), js(x['title']), js(x['summary']), ', '.join(js(t) for t in x['tags']),
        js('weekly/%s/index.html' % x['date'])) for x in issues)
    with io.open(PORTAL, encoding='utf-8', newline='') as f:
        t = f.read()
    nl = '\r\n' if '\r\n' in t else '\n'
    t2, n = re.subn(r'(/\* @weekly-build:start[^\n]*\n).*?([ \t]*/\* @weekly-build:end)',
                    lambda m: m[1] + rows.replace('\n', nl) + m[2], t, flags=re.S)
    if n != 1:
        sys.exit('index.html 裡找不到 @weekly-build 的兩個記號，首頁清單沒有更新。')
    if t2 != t:
        with io.open(PORTAL, 'w', encoding='utf-8', newline='') as f:
            f.write(t2)
    print('已產生 %d 期的頁面，首頁清單已更新' % len(issues))


PAGE = '''<!doctype html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}｜產業週報 {date}</title>
<meta name="description" content="{summary}">
<meta name="theme-color" content="#07090d">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Barlow+Condensed:wght@500;600&family=IBM+Plex+Mono:wght@400;500&family=Noto+Sans+TC:wght@400;500;700&display=swap">
<link rel="stylesheet" href="../weekly.css">
</head>
<body>
<!-- 由 scripts/build_weekly.py 產生：文字請改同資料夾的 issue.json，再執行 python scripts/build_weekly.py build -->
<a class="skip" href="#main">跳到內容</a>
<header class="bar">
  <a class="bar__home" href="../../index.html">← AI 產業投資地圖</a>
  <a class="bar__pdf" href="{pdf}" target="_blank" rel="noopener">PDF</a>
</header>
<div class="wrap">
  <div class="intro">
    <p class="intro__meta"><b>{issue}</b><time datetime="{iso}">{date}</time></p>
    <h1>{title}</h1>
    <p class="intro__sum">{summary}</p>
    <p class="intro__by">{authors}</p>
    <nav aria-label="本期內容">
      <ol class="toc">
{toc}
      </ol>
    </nav>
  </div>
  <main id="main">
{slides}
    <nav class="steps" aria-label="其他期數">{older}{newer}</nav>
    <p class="legal">本週報僅供研究參考，不構成任何投資建議。</p>
  </main>
</div>
<script src="../weekly.js" defer></script>
</body>
</html>
'''


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    ap = argparse.ArgumentParser(description='把週報簡報放上網站')
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('add', help='新增或更新一期')
    p.add_argument('pptx')
    for k in ('title', 'summary', 'tags', 'date', 'issue'):
        p.add_argument('--' + k, default='')
    sub.add_parser('build', help='依 issue.json 重新產生頁面與首頁清單')
    a = ap.parse_args()
    add(a) if a.cmd == 'add' else build()
