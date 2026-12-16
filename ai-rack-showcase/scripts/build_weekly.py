"""把週報簡報（.pptx 或 .pdf）變成網站上的一期週報。

新增或更新一期（日期取檔名開頭的 8 位數字，例如 20261215投資周報_….pptx）：
    python scripts/build_weekly.py add "C:/…/20261215投資周報_標題.pptx" ^
        --title "標題" --summary "一句話重點" --tags "標籤一,標籤二" ^
        --brief "C:/…/短版.docx" --detail "C:/…/詳細版.docx"
    （--brief、--detail 是文字報告，可以只給一份或都不給；沒給的沿用原本的）
只改了 weekly/<日期>/issue.json 的文字，重新產生頁面與首頁清單：
    python scripts/build_weekly.py build

每一期放在 weekly/<日期>/：
    issue.json        標題、摘要、標籤、每頁的標題與資料來源（可以手動改，改完執行 build）
    index.html        閱讀頁（程式產生，不要手動改；版型在本檔的 PAGE，樣式在 weekly/weekly.css）
    slides/NN.webp    每頁的圖（2400 寬；NN-m.webp 是 1200 寬）
    weekly-<日期>.pdf 下載用的 PDF（文字報告是 …-brief.pdf、…-detail.pdf）
    brief.html、detail.html            短版、詳細版報告的閱讀頁（程式產生）
    brief.part.html、detail.part.html  報告內文，由 Word 轉成；可以手動改，改完執行 build
首頁 index.html 的 WEEKLY_REPORTS 裡，@weekly-build 兩個記號之間的清單也由這支程式更新。

原始 .pptx 不會放上網站：備忘稿裡可能有內部筆記。備忘稿只會取出「名稱 + 網址」的資料來源，而且只在投影片本身沒有連結時才用。

需要：Windows 上的 WPS Office 或 PowerPoint（.pptx 轉 PDF，版面才會和簡報一致）、LibreOffice（.docx 轉 PDF），以及
    python -m pip install python-pptx python-docx pymupdf pillow
"""
import argparse
import datetime
import html
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEEKLY = os.path.join(ROOT, 'weekly')
PORTAL = os.path.join(ROOT, 'index.html')
WIDTHS = {'': 2400, '-m': 1200}
AUTHORS = 'Ralph, Dan, Morris'
REPORTS = {'brief': '短版', 'detail': '詳細版'}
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


def spaced(t):
    """PDF 抽出來的文字，中文和英數字之間的空格時有時無：一律補上一個"""
    t = re.sub(r'(?<=[\u3400-\u9fff])(?=[A-Za-z0-9+−])|(?<=[A-Za-z0-9%])(?=[\u3400-\u9fff])', ' ', t)
    return clean(t)


def pdf_links(page):
    """PDF 頁面上的連結：[(連結範圍裡的文字, 網址)]，由左到右"""
    return [(spaced(page.get_textbox(l['from']).replace('\n', '')), l['uri'])
            for l in sorted((l for l in page.get_links() if l.get('uri')), key=lambda l: (round(l['from'].y0 / 6), l['from'].x0))]


def save_pdf(doc, path, title):
    """存成下載用的 PDF：換掉原檔的作者、軟體等資訊，只留標題與作者，並縮小檔案"""
    doc.set_metadata({'title': title, 'author': AUTHORS})
    doc.del_xml_metadata()
    doc.subset_fonts()
    tmp = path + '.tmp'
    doc.save(tmp, garbage=4, deflate=True, use_objstms=1)
    for _ in range(5):                          # 防毒或預覽程式可能暫時鎖住舊檔
        try:
            return os.replace(tmp, path)
        except PermissionError:
            time.sleep(1)
    os.remove(tmp)
    sys.exit('%s 正被其他程式開啟，請關掉後再執行一次。' % path)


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
    topic = re.split(r'by\s+(?=[A-Z])', clean(' '.join(header)))[0].strip()
    below = [r for r in rows if head['mid'] < r['mid'] < head['mid'] + h * .1 and r['parts'][0]['x'] < w * .1
             and r['size'] < head['size'] * .75 and len(r['t']) > 24
             and all(b['x'] - a['x1'] < 20 for a, b in zip(r['parts'], r['parts'][1:]))]      # 中間有大空隙的是表格
    return head['t'], (below[0]['t'] if below else ''), topic


def add(a):
    import pymupdf
    from PIL import Image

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
    if a.pptx.lower().endswith('.pdf'):
        shutil.copyfile(a.pptx, raw)
        doc = pymupdf.open(raw)
        shown = None
    else:
        from pptx import Presentation
        to_pdf(a.pptx, raw)
        doc = pymupdf.open(raw)
        shown = [s for s in Presentation(a.pptx).slides if s._element.get('show') != '0']
        if len(doc) != len(shown):
            sys.exit('PDF 有 %d 頁，簡報有 %d 頁，對不起來。' % (len(doc), len(shown)))

    for f in os.listdir(os.path.join(out, 'slides')):
        os.remove(os.path.join(out, 'slides', f))
    slides = []
    for i, page in enumerate(doc, 1):
        pix = page.get_pixmap(matrix=pymupdf.Matrix(*[WIDTHS[''] * 1.0 / page.rect.width] * 2), alpha=False)
        im = Image.frombytes('RGB', (pix.width, pix.height), pix.samples)
        for tag, w in WIDTHS.items():
            o = im if im.width == w else im.resize((w, round(im.height * w / im.width)), Image.LANCZOS)
            o.save(os.path.join(out, 'slides', '%02d%s.webp' % (i, tag)), quality=86, method=6)
        head, lead, topic = page_heads(page)
        if shown is None:
            head, lead, topic = spaced(head), spaced(lead), spaced(topic)
            links = pdf_links(page)
        else:
            links = slide_links(shown[i - 1].shapes) or note_links(shown[i - 1])
        seen, src = set(), []
        for label, url in links:
            label = re.sub(r'^來源\s*[｜|]\s*', '', clean(label))
            if label and url.startswith('http') and url not in seen:
                seen.add(url)
                src.append({'label': label, 'url': url})
        slides.append({'title': head, 'topic': topic, 'lead': lead, 'sources': src,
                       'size': [WIDTHS[''], round(pix.height * WIDTHS[''] / pix.width)]})

    title = a.title or old.get('title') or slides[0]['title']
    save_pdf(doc, os.path.join(out, 'weekly-%s.pdf' % date), '產業週報 %s｜%s' % (date, title))
    doc.close()
    os.remove(raw)
    reports = {r['key']: r for r in old.get('reports', [])}
    for key in REPORTS:
        if getattr(a, key):
            reports[key] = add_report(getattr(a, key), key, date, out)
    write_json(os.path.join(out, 'issue.json'), {
        'date': date, 'issue': a.issue or old.get('issue') or 'W%02d' % d.isocalendar()[1], 'title': title,
        'summary': a.summary or old.get('summary', ''),
        'tags': [t.strip() for t in a.tags.split(',') if t.strip()] if a.tags else old.get('tags', []),
        'reports': [reports[k] for k in REPORTS if k in reports], 'slides': slides})
    print('%s：%d 頁' % (date, len(slides)))
    build()


# ---------------------------------------------------------------- 文字報告（Word）→ PDF、網頁內文

def docx_to_pdf(path, pdf):
    """用 LibreOffice 轉 PDF（頁數和 Word 一致；WPS 會多出一頁）。只處理暫存的複本。
    複本先拿掉內嵌字型：那是只含部分字的子集，缺的字會換成別的字型，同一行忽粗忽細。"""
    exe = shutil.which('soffice') or r'C:\Program Files\LibreOffice\program\soffice.exe'
    if not os.path.exists(exe):
        sys.exit('找不到 LibreOffice，無法把 Word 報告轉成 PDF。')
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, 'report.docx')
        with zipfile.ZipFile(path) as z, zipfile.ZipFile(src, 'w', zipfile.ZIP_DEFLATED) as o:
            for i in z.infolist():
                data = z.read(i.filename)
                if i.filename.endswith('.odttf'):
                    continue
                if i.filename == 'word/fontTable.xml':
                    data = re.sub(rb'<w:embed(Regular|Bold|Italic|BoldItalic)\b[^>]*/>', b'', data)
                elif i.filename == 'word/_rels/fontTable.xml.rels':
                    data = re.sub(rb'<Relationship [^>]*odttf[^>]*/>', b'', data)
                o.writestr(i, data)
        subprocess.run([exe, '--headless', '--convert-to', 'pdf', '--outdir', tmp, src], capture_output=True, timeout=300)
        made = os.path.join(tmp, 'report.pdf')
        if not os.path.exists(made):
            sys.exit('Word 報告轉 PDF 失敗（LibreOffice 開著的話請先關掉再試）。')
        shutil.copyfile(made, pdf)


def inline(p):
    """段落裡的文字：連結變成 <a>，整段不全是粗體時保留粗體"""
    from docx.oxml.ns import qn
    from docx.text.hyperlink import Hyperlink
    parts, code, field = [], None, ''           # code、field：用功能變數（HYPERLINK "…"）寫的連結
    for x in p.iter_inner_content():
        if isinstance(x, Hyperlink):
            parts.append((x.text, x.url, bool(x.runs and all(r.bold for r in x.runs))))
            continue
        for el in x._r:
            kind = el.get(qn('w:fldCharType')) if el.tag == qn('w:fldChar') else ''
            if kind == 'begin':
                code = ''
            elif el.tag == qn('w:instrText') and code is not None:
                code += el.text or ''
            elif kind == 'separate':
                m = re.search(r'HYPERLINK\s+"([^"]+)"(?:.*?\\l\s+"([^"]+)")?', code or '')
                field, code = (m[1] + ('#' + m[2] if m[2] else '')) if m else '', None
            elif kind == 'end':
                field = ''
        if x.text and field and parts and parts[-1][1] == field:
            parts[-1] = (parts[-1][0] + x.text, field, parts[-1][2])
        else:
            parts.append((x.text, field, bool(x.bold)))
    mixed = len({b for t, _, b in parts if t.strip()}) > 1
    out = ''
    for t, url, bold in parts:
        h = E(t)
        if url.startswith('http'):
            h = '<a href="%s" target="_blank" rel="noopener noreferrer">%s</a>' % (E(url), h)
        out += '<b>%s</b>' % h if bold and mixed and t.strip() and not url else h
    return out.strip()


def fill_of(el):
    from docx.oxml.ns import qn
    shd = el.find(qn('w:shd')) if el is not None else None
    return (shd.get(qn('w:fill')) or '').upper() if shd is not None else ''


def table_html(t):
    """表格：數字欄靠右、漲紅跌綠、原稿加底色的列與儲存格照樣強調"""
    rows = []
    for k, r in enumerate(t.rows):
        cells, fills = [], []
        for j, c in enumerate(r.cells):
            p = c.paragraphs[0]
            run = next((x for x in p.runs if x.text.strip()), None)
            rgb = str(run.font.color.rgb) if run is not None and run.font.color is not None and run.font.color.type else ''
            fill = fill_of(c._tc.tcPr)
            fills.append(fill)
            cls = [n for n, on in (('n', p.alignment == 2), ('up', rgb == 'AE3F42'), ('down', rgb == '146B54'), ('pick', fill == 'F1C46A')) if on]
            tag = 'th' if k == 0 or j == 0 else 'td'
            cells.append('<%s%s%s>%s</%s>' % (tag, ' scope="%s"' % ('col' if k == 0 else 'row') if tag == 'th' else '',
                                              ' class="%s"' % ' '.join(cls) if cls else '', E(clean(c.text)), tag))
        strong = k and fills.count('DFE8F4') > len(fills) / 2
        rows.append('<tr%s>%s</tr>' % (' class="hl"' if strong else '', ''.join(cells)))
    return '<div class="tbl" tabindex="0" role="region" aria-label="表格：%s"><table data-cols="%d"><thead>%s</thead><tbody>%s</tbody></table></div>' % (
        E(clean(t.rows[0].cells[0].text)), len(t.columns), rows[0], ''.join(rows[1:]))


def report_body(path):
    """把 Word 報告轉成網頁內文。回傳（標題, HTML, 目錄 [(id, 標題)]）。
    規則（和報告的版型一致）：「01　…」是一節的開頭；Heading 1 是節標題；Heading 2 是小標；
    有底色的段落是重點；「資料來源」是來源；10 級字是註解。"""
    import docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph
    d = docx.Document(path)
    blocks = [Paragraph(el, d) if el.tag.endswith('}p') else Table(el, d)
              for el in d.element.body.iterchildren() if el.tag.endswith(('}p', '}tbl'))]
    blocks = [b for b in blocks if isinstance(b, Table) or b.text.strip()]
    title = re.sub(r'^\d{4}/\d{2}/\d{2}(（.）)?\s*', '', clean(blocks[0].text))
    out, toc, n, i = ['<section class="sec sec--core">'], [], 0, 1
    while i < len(blocks):
        b = blocks[i]
        i += 1
        if isinstance(b, Table):
            out.append(table_html(b))
            continue
        text, style = clean(b.text), b.style.name
        run = next((r for r in b.runs if r.text.strip()), None)
        size = run.font.size.pt if run is not None and run.font.size else 0
        m = re.match(r'(\d{2})[\s　]+(.+)', text)
        if m and style == 'Normal' and size >= 12:
            n += 1
            head, kick = m[2], ''
            if i < len(blocks) and not isinstance(blocks[i], Table) and blocks[i].style.name == 'Heading 1':
                head, kick = clean(blocks[i].text), '<p class="sec__kick">%s</p>' % E(m[2])
                i += 1
            toc.append(('s%d' % n, head))
            out.append('</section>\n<section class="sec" id="s%d" aria-labelledby="t%d">%s<h2 id="t%d">%s</h2>' % (n, n, kick, n, E(head)))
        elif style.startswith('Heading'):
            out.append('<h3>%s</h3>' % inline(b))
        elif text.startswith('資料來源'):
            links = re.findall(r'<a .*?</a>', inline(b))
            out.append('<p class="refs"><b>資料來源</b>%s</p>' % ''.join(links))
        elif fill_of(b._p.pPr):
            out.append('<p class="key">%s</p>' % E(text))
        else:
            out.append('<p%s>%s</p>' % (' class="note"' if size and size <= 10 else '', inline(b)))
    return title, '\n'.join(out + ['</section>']), toc


def add_report(path, key, date, out):
    import pymupdf
    title, body, toc = report_body(path)
    write(os.path.join(out, key + '.part.html'), body + '\n')
    raw = os.path.join(tempfile.gettempdir(), 'weekly-raw-%s-%s.pdf' % (date, key))
    docx_to_pdf(path, raw)
    doc = pymupdf.open(raw)
    pages = len(doc)
    save_pdf(doc, os.path.join(out, 'weekly-%s-%s.pdf' % (date, key)), '產業週報 %s｜%s（%s）' % (date, title, REPORTS[key]))
    doc.close()
    os.remove(raw)
    print('%s：%s，%d 節，PDF %d 頁' % (REPORTS[key], title, len(toc), pages))
    return {'key': key, 'title': title, 'pages': pages}


# ---------------------------------------------------------------- 頁面與首頁清單

def write(path, text):
    with io.open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(text)


def write_json(path, data):
    write(path, json.dumps(data, ensure_ascii=False, indent=1) + '\n')


def phrases(h):
    """標題只在標點後面換行，不會切在詞中間（h 是已經跳脫過的文字）"""
    return ''.join('<span class="ph">%s</span>' % p for p in re.findall(r'[^，：｜？！　]+[，：｜？！　]*|[，：｜？！　]+', h))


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


def page_html(x, newer, older, key=''):
    """key 空白是投影片頁，否則是 REPORTS 裡的文字報告"""
    def step(o, word, cls):
        return ('<a class="step %s" href="../%s/index.html"><small>%s　%s</small>%s</a>'
                % (cls, o['date'], word, o['date'].replace('-', '/'), E(o['title']))) if o else '<span></span>'
    reports = x.get('reports', [])
    views = ''
    if reports:
        items = [('', '投影片', len(x['slides']))] + [(r['key'], REPORTS[r['key']], r['pages']) for r in reports]
        views = '\n    <nav class="views" aria-label="閱讀版本">%s</nav>' % ''.join(
            '<a href="%s.html"%s>%s<small>%d 頁</small></a>' % (k or 'index', ' aria-current="page"' if k == key else '', w, n)
            for k, w, n in items)
    if key:
        with open(os.path.join(WEEKLY, x['date'], key + '.part.html'), encoding='utf-8') as f:
            body = f.read().rstrip()
        toc = [(a, html.unescape(t)) for a, t in re.findall(r'<section class="sec" id="(s\d+)".*?<h2[^>]*>(.*?)</h2>', body, re.S)]
        body = re.sub(r'(<h([23])[^>]*>)([^<]+)(</h\2>)', lambda m: m[1] + phrases(m[3]) + m[4], body)
        main = '<article class="report">\n%s\n</article>' % body
    else:
        toc = [('p%d' % i, s['title']) for i, s in enumerate(x['slides'], 1)]
        main = '\n'.join(slide_html(s, i) for i, s in enumerate(x['slides'], 1))
    return PAGE.format(
        title=E(x['title']), heading=phrases(E(x['title'])), tail='（%s）' % REPORTS[key] if key else '', summary=E(x['summary']), issue=E(x['issue']),
        iso=x['date'], date=x['date'].replace('-', '/'), authors=E(AUTHORS), views=views,
        pdf='weekly-%s%s.pdf' % (x['date'], '-' + key if key else ''),
        toc='\n'.join('        <li><a href="#%s"><b>%02d</b><span>%s</span></a></li>' % (a, i, E(t)) for i, (a, t) in enumerate(toc, 1)),
        main=main, older=step(older, '上一期', 'step--old'), newer=step(newer, '下一期', 'step--new'))


def build():
    issues = []
    for d in sorted(os.listdir(WEEKLY), reverse=True):
        p = os.path.join(WEEKLY, d, 'issue.json')
        if os.path.exists(p):
            with open(p, encoding='utf-8') as f:
                issues.append(json.load(f))
    for k, x in enumerate(issues):
        near = issues[k - 1] if k else None, issues[k + 1] if k + 1 < len(issues) else None
        for key in [''] + [r['key'] for r in x.get('reports', [])]:
            write(os.path.join(WEEKLY, x['date'], (key or 'index') + '.html'), page_html(x, *near, key))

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
<title>{title}{tail}｜產業週報 {date}</title>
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
    <h1>{heading}</h1>
    <p class="intro__sum">{summary}</p>
    <p class="intro__by">{authors}</p>{views}
    <nav aria-label="本期內容">
      <ol class="toc">
{toc}
      </ol>
    </nav>
  </div>
  <main id="main">
{main}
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
    p.add_argument('pptx', help='簡報 .pptx，或已經轉好的 .pdf')
    for k in ('title', 'summary', 'tags', 'date', 'issue', 'brief', 'detail'):
        p.add_argument('--' + k, default='')
    sub.add_parser('build', help='依 issue.json 重新產生頁面與首頁清單')
    a = ap.parse_args()
    add(a) if a.cmd == 'add' else build()
