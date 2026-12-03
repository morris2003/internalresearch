# 公司研究頁（膜淨材料、凌嘉科）

公司研究頁，從「AI 產業投資地圖」3D 入口網頁的資訊卡點進來。每一頁的開場是 Blender 渲染的產品序列圖：讀者往下捲，產品會轉動、拆開；接著由淺入深介紹公司的能力、產品、競爭態勢與未來發展。

| 資料夾 | 公司 | 主視覺 | 部署後的網址 |
|---|---|---|---|
| `membrane/` | 膜淨材料（未掛牌） | Qflow 中空纖維過濾器：外觀 → 拆開兩端 → 膜絲束 → 封裝端面 | `https://<你的帳號>.github.io/ai-rack-showcase/company/membrane/` |
| `lincotech/` | 凌嘉科技（3644） | CORONA 濺鍍機：整機 → 上料站 → SiP 封裝 → 屏蔽鍍膜（示意） | `https://<你的帳號>.github.io/ai-rack-showcase/company/lincotech/` |

威剛的研究頁暫時下架；入口網頁的威剛卡片保留，報告按鈕顯示「撰寫中」。

`blender-source/` 是主視覺的 Blender 場景與渲染程式，網頁不會用到；會跟著 repo 一起公開，不想公開可以整個刪掉。

---

## 每一頁的檔案

```
membrane/
├─ index.html        整頁（樣式、程式都在裡面）
├─ poster-d.webp     開場封面圖（桌機），也是序列的第 0 張
├─ poster-m.webp     開場封面圖（手機）
└─ frames/
   ├─ d/q-000.webp …  桌機用的序列圖（1200×900）
   └─ m/q-000.webp …  手機用的序列圖（720×540）
```

## 放上 GitHub Pages

研究頁跟入口網頁在同一個 repo，一起推上去就會一起發布，不用另外設定（步驟見上一層的 `README.md`）。

- 入口網頁卡片的報告按鈕用相對路徑連到這裡（`company/membrane/index.html`），repo 名稱叫什麼都可以。
- 研究頁左上角「AI 產業投資地圖」連回入口網頁，網址在每一頁最下面的 `PAGE.portalUrl`（預設 `../../index.html`，也就是往上兩層的入口網頁）。
- 新增一家公司的研究頁：複製一個資料夾（例如 `company/newco/`），改內容與主視覺，再到入口網頁的 `COMPANIES` 把 `reports` 的 `url` 填成 `company/newco/index.html`。

## 在自己電腦上看

序列圖是另外的檔案，直接雙擊 `index.html` 有些瀏覽器會擋。在 `ai-rack-showcase` 資料夾裡開一個簡單的網頁伺服器，再打開 <http://localhost:8000/company/membrane/>：

```bash
python3 -m http.server 8000
```

## 改內容

- 內容都在 `index.html` 的 `<main>` 裡，一段一個 `<section>`：`#summary` 一頁看懂、`#capability` 核心能力、`#products` 產品與合作、`#competition` 競爭態勢、`#outlook` 未來發展。
- **由淺入深**：每段先放一句結論（`.takeaway`）和幾個重點；細節收在 `<details class="more">`（畫面上的「看細節」）。新增內容時，讀者一定要知道的放外面，其餘放進「看細節」。
- **標籤**：
  - `公司說法`：公司自己的說法，未經獨立驗證。
  - `研究研判`：依公開資料整理的判斷。
  - `待驗證`：方向或計畫，還沒有公開證據。
  - `部門研究`：引用部門自己的研究報告（〈薄膜產業深度研究〉）。
- **來源**：直接寫在句子後面，用短名稱連到原始資料（另開新分頁），頁尾不另列清單。寫法：

  ```html
  ……2026 年 6 月登錄興櫃。<span class="refs"><a class="ref" target="_blank" rel="noopener" href="https://原始資料網址" title="完整名稱 · 發布單位，日期">短名稱</a></span>
  ```

  同一句有好幾個來源時，把幾個 `<a class="ref" …>` 都放進同一個 `<span class="refs">`，畫面會顯示成〔櫃買公告・法說簡報〕。`title` 寫完整名稱與日期，滑鼠移上去會看到。沒有網址的內部資料（例如部門研究）用 `<span class="ref" title="…">部門研究</span>`。
- **主視覺的分段文字**：`#stepList` 的每一個 `<li>`。`data-from`／`data-to` 是這一段對應第幾張到第幾張圖（從 0 起算），不要改；只改 `<b>` 標題和 `<p hidden>` 那一句。
- **語氣**：一律第三人稱的陳述句，不用「我們」「本報告」，也不用問句。數字要寫期間與來源。

### 資料原則

- 凌嘉科：依決定，頁面上**沒有**任何取自公司法說簡報的數字（營收、成長率、毛利率、EPS、市佔、台數）。營收只用櫃買中心的官方月營收（單位依交叉核算推定為千元）。簡報只用於非數字的描述，並註明出處。
- 膜淨：未掛牌，沒有公開營收。〈塑膠側流濾水器 10 款〉依決定不放、不連結。

## 主題

預設暗色，右上角可以切換成亮色；讀者的選擇會記在他自己的瀏覽器裡。顏色在 `<style>` 最前面的兩段：`:root`（暗色）與 `:root[data-theme="light"]`（亮色）。

## 重新渲染主視覺（Blender）

`blender-source/<公司>/` 裡有：

- `blender/scene.py`：建立場景，包括材質、燈光、鏡頭與動畫。
- `blender/render_seq.py`：渲染。
- `src/` 底下是原始 3D 模型。

序列圖是透明背景的 PNG，同一組圖在暗色、亮色主題都能用。

1. 安裝 Python 3.13，再安裝 Blender 的 Python 模組與圖片工具：

   ```bash
   python3 -m pip install bpy==5.3.0 pillow
   ```

2. 渲染（以膜淨為例，在 `blender-source/membrane/blender/` 裡執行；`--skip-existing` 可以接著上次中斷的地方繼續）：

   ```bash
   python3 render_seq.py --frames 0-87 --res 1200x900 --samples 32 --out ../frames-png --skip-existing
   ```

   張數：膜淨 88 張（0–87）、凌嘉科 96 張（0–95）。檔名前綴分別是 `qflow_`、`corona_`。只用處理器渲染時，一張約 1 分鐘。

3. 轉成網頁用的 WebP，放進該頁的 `frames/`：

   ```bash
   python3 ../../tools/png2webp.py ../frames-png ../../../membrane/frames qflow_ --d 1200x900 --m 720x540 --qd 76 --qm 76
   ```

凌嘉科多一個步驟：從整機推近到封裝（第 45–53 張）和拉回整機（第 76–84 張）是「整機」與「只有封裝」兩組圖交叉淡入淡出，要各渲染一次再混合：

```bash
python3 render_seq.py --frames 45-53,76-84 --res 1200x900 --samples 32 --island far --out ../frames-far
python3 render_seq.py --frames 45-53,76-84 --res 1200x900 --samples 32 --island near --out ../frames-near
python3 blend_frames.py ../frames-far ../frames-near ../frames-png
```

想改鏡頭、動作或分段：改 `scene.py`，再同時調整網頁 `#stepList` 的 `data-from`／`data-to` 和程式裡的 `SEQ.count`。

## 注意事項

- 內容僅供內部研究參考，不構成投資建議。
- 主視覺是示意圖：膜淨依 Qflow 型錄照片與規格建模、凌嘉科用內部建立的 3D 模型（非公司提供），比例與細節不代表實品。
- 來源連結查閱於 2026 年 12 月；外部網站改版後連結可能失效。
