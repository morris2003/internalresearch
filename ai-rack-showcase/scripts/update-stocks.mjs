#!/usr/bin/env node
/* #####################################################################
   每日股價更新程式（GitHub Actions 每天早上 07:40 執行一次，08:00 前後資料就位）
   ---------------------------------------------------------------------
   流程：
     1. 讀 index.html 裡 COMPANIES 的 ticker（股票代號）
     2. 向三個公開資料來源要資料：上市（證交所）、上櫃、興櫃（櫃買中心）
     3. 把用得到的代號整理成網頁要的格式，寫進 data/stocks.json

   原則：寧可沿用昨天的資料，也不寫入壞資料。
     • 某個來源抓不到、代號找不到、當天沒有成交價、日期不合理 → 那一檔沿用舊資料，並印出警告
     • 興櫃的資料在盤中會一直變動，只採用收盤（15:00）之後的
     • 內容沒有變動 → 不重寫檔案（排程只有在真的有新資料時才會提交）
     • 有來源完全抓不到，或有股價超過 10 天沒更新 → 抓得到的照樣寫入、程式正常結束，
       但會回報「需要檢查」；排程最後會因此亮紅燈，GitHub 會寄信通知

   用法：
     node scripts/update-stocks.mjs                正式執行：代號取自 index.html，有變動就寫入 data/stocks.json
     node scripts/update-stocks.mjs --dry-run      試跑：一樣抓資料、印出結果，但不寫檔
     node scripts/update-stocks.mjs 3260 2330      測試：只查指定的代號並印出結果，不會改動 data/stocks.json
     node scripts/update-stocks.mjs 3260 --write   （少用）把指定代號的結果寫進檔案；檔案裡其他代號會被移除
     node scripts/update-stocks.mjs --help         印出這幾行用法

   需求：Node.js 20 以上，不需要安裝任何套件。
   日常維護通常只會動到「① 設定」這一區。
   ##################################################################### */

import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

/* #####################################################################
   ① 設定
   ##################################################################### */

/* 檔案位置一律以「這支程式所在的資料夾」為準，從哪個目錄執行都一樣 */
const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const PAGE_FILE = path.join(ROOT, 'index.html');
const DATA_FILE = path.join(ROOT, 'data', 'stocks.json');

/* 寫進 stocks.json 的「資料來源」說明 */
const SOURCE_NOTE = 'TWSE OpenAPI、TPEx OpenAPI';

/* 連線設定
   timeoutMs      每次最多等 60 秒（上櫃那一份資料有好幾 MB，正常也要十幾秒）
   retryWaitMs    失敗後隔 5 秒、20 秒各再試一次（所以每個來源最多試 3 次）
   sameHostWaitMs 同一台主機的兩個網址之間停 1 秒（見 ④ loadAllMarkets 的說明） */
const NETWORK = {
  timeoutMs: 60_000,
  retryWaitMs: [5_000, 20_000],
  sameHostWaitMs: 1_000,
  userAgent: 'Mozilla/5.0 (compatible; daily-quote-updater/1.0)',
};

/* 股價超過這麼多天（日曆天，含週末假日）沒有更新，就回報「需要檢查」。
   10 天可以涵蓋一般的連假。農曆春節封關比較長的年份，連假最後一兩天可能因此亮紅燈；
   看摘要頁確認只是放假就不用處理，也可以把這個數字調大。 */
const STALE_AFTER_DAYS = 10;

/* 三個資料來源。排列順序就是優先順序：
   同一個代號如果出現在不只一個市場，以排在前面的為準（上市 → 上櫃 → 興櫃）。
     codeField       「股票代號」在該來源裡的欄位名稱
     requiredFields  程式會讀的欄位（對照見 ③）。回傳的資料少了任何一個，這個來源就算「抓取失敗」；
                     這樣交易所改了欄位名稱時，才不會被誤認成「當天沒有成交」
     minRows         正常至少會有幾筆；比這個少代表資料不完整，同樣算失敗
                     （2026-12 實測：上市約 1,400 筆、上櫃約 13,700 筆、興櫃約 380 筆）
     toQuote         負責欄位對照的函式（見 ③）
     timeField、finalFromTime
                     只有興櫃有：「資料時間」的欄位名稱，以及幾點（時分秒）之後才算收盤後的資料（見 ③） */
export const SOURCES = [
  {
    market: '上市',
    url: 'https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL',
    codeField: 'Code',
    requiredFields: [
      'Date', 'Code', 'Name', 'ClosingPrice', 'Change',
      'OpeningPrice', 'HighestPrice', 'LowestPrice', 'TradeVolume',
    ],
    minRows: 500,
    toQuote: quoteFromTwse,
  },
  {
    market: '上櫃',
    url: 'https://www.tpex.org.tw/openapi/v1/tpex_mainboard_daily_close_quotes',
    codeField: 'SecuritiesCompanyCode',
    requiredFields: [
      'Date', 'SecuritiesCompanyCode', 'CompanyName', 'Close', 'Change',
      'Open', 'High', 'Low', 'TradingShares',
    ],
    minRows: 500,
    toQuote: quoteFromTpex,
  },
  {
    market: '興櫃',
    url: 'https://www.tpex.org.tw/openapi/v1/tpex_esb_latest_statistics',
    codeField: 'SecuritiesCompanyCode',
    requiredFields: [
      'Date', 'Time', 'SecuritiesCompanyCode', 'CompanyName', 'Average', 'PreviousAveragePrice',
      'Highest', 'Lowest', 'TransactionVolume',
    ],
    minRows: 100,
    toQuote: quoteFromEsb,
    timeField: 'Time',
    finalFromTime: '150000',
  },
];

/* 合法的股票代號：數字開頭，共 4～6 碼，後面可以帶大寫英文字母（例如 2330、00878、2881A、00679B） */
const TICKER_PATTERN = /^\d[0-9A-Z]{3,5}$/;

/* 用法說明（加 --help，或指令參數寫錯時印出來） */
const USAGE = [
  '用法：',
  '  node scripts/update-stocks.mjs                正式執行（代號取自 index.html，有變動就寫檔）',
  '  node scripts/update-stocks.mjs --dry-run      試跑：抓資料、印出結果，不寫檔',
  '  node scripts/update-stocks.mjs 3260 2330      測試：只查指定的代號、印出結果，不寫檔',
  '  node scripts/update-stocks.mjs 3260 --write   把指定代號的結果寫進檔案（檔案裡其他代號會被移除）',
  '  node scripts/update-stocks.mjs --help         印出這幾行用法',
].join('\n');

/* #####################################################################
   ② 小工具：把交易所給的「文字」轉成數字、日期
   ##################################################################### */

function isPlainObject(value) {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}

/* 文字 → 數字。
   可接受：'1,234.50'、'+4.00'、'-0.05 '、' 286.00'
   轉不出來的（''、'--'、' ---'、'X'、'除息' …）一律回傳 null，絕不回傳 NaN。 */
export function parseNumber(text) {
  if (typeof text === 'number') return Number.isFinite(text) ? text : null;
  if (typeof text !== 'string') return null;
  const cleaned = text.replace(/[\s,]/g, '').replace(/^\+/, '');
  if (!/^-?\d+(\.\d+)?$/.test(cleaned)) return null;
  return Number(cleaned);
}

/* 價格：一定要大於 0。交易所會用 0 或 '---' 表示「當天沒有成交」。 */
export function parsePrice(text) {
  const value = parseNumber(text);
  return value !== null && value > 0 ? value : null;
}

/* 成交股數：不能是負數（0 是合法的） */
export function parseVolume(text) {
  const value = parseNumber(text);
  return value !== null && value >= 0 ? value : null;
}

/* 四捨五入到小數 2 位（先取絕對值再補回正負號，正數和負數的進位方式才會一致） */
export function round2(value) {
  const rounded = Math.round((Math.abs(value) + Number.EPSILON) * 100) / 100;
  if (rounded === 0) return 0;
  return value < 0 ? -rounded : rounded;
}

/* 漲跌幅（%）＝ 漲跌 ÷ 前一日價格 × 100，四捨五入到小數 2 位；前一日價格 ＝ 今日價格 − 漲跌。
   算不出來（缺資料，或前一日價格不是正數）就回傳 null。
   為什麼先換成整數再算：電腦的小數有極小的誤差（18.6 − (−0.6) 會變成 19.200000000000003），
   碰到剛好要進位的情況（例如 −3.125%）就會差 0.01。所以金額一律先乘 10000 變成整數
   （單位：萬分之一元），用整數的除法和餘數來四捨五入，結果才會分毫不差。 */
export function percentChange(close, change) {
  if (close === null || change === null) return null;
  const changeUnits = Math.round(change * 10000);
  const previousUnits = Math.round(close * 10000) - changeUnits;
  if (!(previousUnits > 0)) return null;

  /* 要算的是「漲跌 ÷ 前一日 × 100」再取到小數 2 位，也就是 漲跌 × 10000 ÷ 前一日 取整數，最後除以 100 */
  const scaled = Math.abs(changeUnits) * 10000;
  const remainder = scaled % previousUnits;
  let hundredths = (scaled - remainder) / previousUnits;
  if (remainder * 2 >= previousUnits) hundredths += 1;   // 餘數達到一半就進位（正負都往遠離 0 的方向）
  if (hundredths === 0) return 0;
  return (changeUnits < 0 ? -hundredths : hundredths) / 100;
}

/* 民國日期 '1151201' → 西元 '2026-12-01'（115 + 1911 = 2026）。
   已經是西元 8 碼（'20261201'）也接受；看不懂或不存在的日期回傳 null。 */
export function rocDateToIso(text) {
  const digits = String(text ?? '').replace(/\D/g, '');
  if (digits.length < 6 || digits.length > 8) return null;

  const day = Number(digits.slice(-2));
  const month = Number(digits.slice(-4, -2));
  let year = Number(digits.slice(0, -4));
  if (digits.length < 8) year += 1911;

  /* 讓 Date 幫忙檢查這一天是否真的存在（例如 13 月、2 月 30 日都會被擋下） */
  const date = new Date(Date.UTC(year, month - 1, day));
  const exists = date.getUTCFullYear() === year && date.getUTCMonth() === month - 1 && date.getUTCDate() === day;
  if (!exists) return null;

  return `${year}-${String(month).padStart(2, '0')}-${String(day).padStart(2, '0')}`;
}

/* 是不是「2026-12-01」這種寫法、而且真的存在的日期（檔案裡的舊資料可能被手動改過，用之前先確認）。
   做法：請 Date 讀進去再寫出來，和原本一模一樣才算數（2 月 30 日會被它自動改成 3 月 2 日，就對不上了） */
function isIsoDate(text) {
  if (typeof text !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(text)) return false;
  const time = Date.parse(text);
  return !Number.isNaN(time) && new Date(time).toISOString().slice(0, 10) === text;
}

/* 現在是台北時間的哪一天（例如 '2026-12-01'）。
   GitHub 的機器用的是 UTC，不能直接拿機器的「今天」；台北時間 ＝ UTC ＋ 8 小時，沒有日光節約時間。 */
export function taipeiDate(now) {
  return new Date(now.getTime() + 8 * 60 * 60 * 1000).toISOString().slice(0, 10);
}

/* 兩個日期相差幾天（'2026-11-21' 到 '2026-12-01' 是 10）；有一邊看不懂就回傳 null */
export function daysBetween(fromDate, toDate) {
  if (!isIsoDate(fromDate) || !isIsoDate(toDate)) return null;
  return Math.round((Date.parse(toDate) - Date.parse(fromDate)) / 86_400_000);
}

/* 資料時間（時分秒）'160005' → 固定 6 碼的文字，可以直接比先後；看不懂回傳 null */
function parseClock(text) {
  const digits = String(text ?? '').trim();
  return /^\d{5,6}$/.test(digits) ? digits.padStart(6, '0') : null;
}

/* #####################################################################
   ③ 欄位對照：把各市場的一列資料，整理成網頁要的格式
   ##################################################################### */

/* 統一輸出的欄位與順序（順序固定，檔案比對才不會出現無謂的差異）。
   興櫃沒有開盤價，所以沒給 open 時就不放這一欄。 */
function makeQuote({ name, market, priceLabel, close, change, open, high, low, volume, date }) {
  const quote = {
    name: String(name ?? '').trim(),
    market,
    priceLabel,
    close,
    change,
    changePct: percentChange(close, change),
  };
  if (open !== undefined) quote.open = open;
  quote.high = high;
  quote.low = low;
  quote.volume = volume;   // 成交量，單位是「股」（三個來源都是）。網頁顯示時會自己換算成「張」（1 張 ＝ 1000 股）
  quote.date = date;
  return quote;
}

/* 上市（證交所 STOCK_DAY_ALL） */
function quoteFromTwse(row) {
  return makeQuote({
    name: row.Name,
    market: '上市',
    priceLabel: '收盤價',
    close: parsePrice(row.ClosingPrice),
    change: parseNumber(row.Change),
    open: parsePrice(row.OpeningPrice),
    high: parsePrice(row.HighestPrice),
    low: parsePrice(row.LowestPrice),
    volume: parseVolume(row.TradeVolume),
    date: rocDateToIso(row.Date),
  });
}

/* 上櫃（櫃買中心 tpex_mainboard_daily_close_quotes） */
function quoteFromTpex(row) {
  return makeQuote({
    name: row.CompanyName,
    market: '上櫃',
    priceLabel: '收盤價',
    close: parsePrice(row.Close),
    change: parseNumber(row.Change),
    open: parsePrice(row.Open),
    high: parsePrice(row.High),
    low: parsePrice(row.Low),
    volume: parseVolume(row.TradingShares),
    date: rocDateToIso(row.Date),
  });
}

/* 興櫃（櫃買中心 tpex_esb_latest_statistics）
   興櫃沒有收盤集合競價，也就沒有「收盤價」：
   改用「當日成交均價」當作價格，漲跌 ＝ 今日均價 − 前一日均價。 */
function quoteFromEsb(row) {
  const average = parsePrice(row.Average);
  const previousAverage = parsePrice(row.PreviousAveragePrice);
  const change = average !== null && previousAverage !== null ? round2(average - previousAverage) : null;
  return makeQuote({
    name: row.CompanyName,
    market: '興櫃',
    priceLabel: '成交均價',
    close: average,
    change,
    high: parsePrice(row.Highest),
    low: parsePrice(row.Lowest),
    volume: parseVolume(row.TransactionVolume),
    date: rocDateToIso(row.Date),
  });
}

/* 這一列是不是「盤中還會變動」的資料？是的話回傳一句說明，不是就回傳空字串。
   上市、上櫃是收盤後才公布的整日資料，不用檢查。
   興櫃不一樣：它是「當日行情」的即時快照，交易時間（09:00～15:00）內一直在更新，
   每一列都帶著資料時間。盤中的均價還會變，所以只採用收盤後的：
     • 資料日比今天（台北時間）早 → 那一天早就收盤了，可以用
     • 資料日就是今天 → 資料時間要在 finalFromTime（15:00:00）或之後才可以用 */
function whyStillTrading(source, row, dataDate, today) {
  if (!source.finalFromTime) return '';
  if (dataDate < today) return '';
  const time = parseClock(row[source.timeField]);
  if (time !== null && time >= source.finalFromTime) return '';
  const timeText = time ? `資料時間 ${time.slice(0, 2)}:${time.slice(2, 4)}` : '看不出資料時間';
  return `${source.market}今天的資料還沒收盤（${timeText}），收盤後才會更新`;
}

/* #####################################################################
   ④ 抓資料：逾時、重試、檢查內容
   ##################################################################### */

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

/* 檢查回傳內容是不是「一列一列、欄位齊全、筆數正常的 JSON 資料」，不是就丟出錯誤（這次抓取算失敗）。
   • 交易所維護時，偶爾會用「成功」的狀態回傳一張 HTML 公告頁
   • 交易所如果改了欄位名稱，或只回傳一小部分資料，也要當成失敗；
     否則會被誤認成「當天沒有成交」或「找不到這個代號」，一直沿用舊資料卻沒有人發現
   （trim 會去掉頭尾的空白，包含某些伺服器加在檔頭的隱形 BOM 字元） */
export function parseRows(body, source) {
  let data;
  try {
    data = JSON.parse(String(body).trim());
  } catch {
    const preview = String(body).trim().slice(0, 40).replace(/\s+/g, ' ');
    throw new Error(`回傳的不是 JSON（可能是維護公告頁），開頭是「${preview}」`);
  }
  if (!Array.isArray(data)) throw new Error('回傳的 JSON 不是資料列表');
  if (data.length === 0) throw new Error('回傳 0 筆資料');

  const first = data[0];
  const missing = source.requiredFields.filter((field) => !isPlainObject(first) || !(field in first));
  if (missing.length) {
    const fields = missing.join('、');
    throw new Error(`資料格式和預期不同，缺少欄位：${fields}（交易所可能改了欄位名稱，要修改程式 ①、③ 的欄位對照）`);
  }
  if (data.length < source.minRows) {
    throw new Error(`只回傳 ${data.length} 筆，正常應該有 ${source.minRows} 筆以上（資料可能不完整）`);
  }
  return data;
}

/* 抓一次。計時器要一路開到「內容讀完」為止，連線卡在一半也能中斷。 */
async function fetchRowsOnce(source, fetchImpl, network) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), network.timeoutMs);
  try {
    const response = await fetchImpl(source.url, {
      signal: controller.signal,
      headers: { 'User-Agent': network.userAgent, Accept: 'application/json' },
    });
    if (!response.ok) throw new Error(`伺服器回應 HTTP ${response.status}`);
    const body = await response.text();
    return parseRows(body, source);
  } catch (error) {
    if (controller.signal.aborted) throw new Error(`超過 ${network.timeoutMs / 1000} 秒沒有回應`);
    throw error;
  } finally {
    clearTimeout(timer);
    /* 不論成功或失敗，最後都把這次連線收掉。
       伺服器回應錯誤（例如 HTTP 503）時內容還沒讀，不收掉的話連線會一直掛在那裡；
       已經正常讀完的連線，再收一次沒有任何影響。 */
    controller.abort();
  }
}

/* 每個來源最多試幾次（第一次 ＋ 重試的次數） */
function attemptsAllowed(network) {
  return network.retryWaitMs.length + 1;
}

/* 抓一個來源：失敗就等一下再試，全部失敗才把最後一次的錯誤往外丟。
   fetchImpl、network 兩個參數只有測試時才會換掉。 */
export async function fetchRows(source, { fetchImpl = globalThis.fetch, network = NETWORK } = {}) {
  const attempts = attemptsAllowed(network);
  let lastError;
  for (let attempt = 1; attempt <= attempts; attempt++) {
    try {
      return await fetchRowsOnce(source, fetchImpl, network);
    } catch (error) {
      lastError = error;
      console.log(`  ${source.market}：第 ${attempt}/${attempts} 次嘗試失敗（${describeError(error)}）`);
      if (attempt < attempts) await sleep(network.retryWaitMs[attempt - 1]);
    }
  }
  throw lastError;
}

/* 把錯誤變成一句看得懂的話（Node 的連線錯誤，真正的原因常藏在 cause 裡） */
function describeError(error) {
  const cause = error?.cause?.code || error?.cause?.message;
  return cause ? `${error.message}：${cause}` : String(error?.message ?? error);
}

/* 從整份資料裡，只留下我們要的代號 → Map（代號 → 那一列） */
export function pickRows(rows, codeField, tickers) {
  const wanted = new Set(tickers);
  const picked = new Map();
  for (const row of rows) {
    const code = String(row?.[codeField] ?? '').trim().toUpperCase();
    if (wanted.has(code) && !picked.has(code)) picked.set(code, row);
  }
  return picked;
}

/* 抓一個市場。不論成功或失敗都回傳同樣形狀的結果，後面比較好處理。 */
async function loadMarket(source, tickers) {
  try {
    const rows = await fetchRows(source);
    return { source, ok: true, total: rows.length, rowsByCode: pickRows(rows, source.codeField, tickers), error: '' };
  } catch (error) {
    return { source, ok: false, total: 0, rowsByCode: new Map(), error: describeError(error) };
  }
}

/* 同一台主機的來源：一個抓完、停一下，再抓下一個 */
async function loadMarketsOneByOne(sources, tickers) {
  const markets = [];
  for (const source of sources) {
    if (markets.length) await sleep(NETWORK.sameHostWaitMs);
    markets.push(await loadMarket(source, tickers));
  }
  return markets;
}

/* 抓全部的市場：不同主機同時進行，同一台主機則排隊（一次只開一個連線）。
   為什麼要排隊：上櫃、興櫃都在櫃買中心的同一台主機上，而上櫃那一份（好幾 MB）
   實測時偶爾會卡住不動直到逾時。一次只連一個比較保守，也不會增加對方的負擔。
   回傳的順序和 SOURCES 相同（也就是優先順序）。 */
async function loadAllMarkets(tickers) {
  const sourcesByHost = new Map();
  for (const source of SOURCES) {
    const host = new URL(source.url).host;
    if (!sourcesByHost.has(host)) sourcesByHost.set(host, []);
    sourcesByHost.get(host).push(source);
  }
  const groups = await Promise.all([...sourcesByHost.values()].map((sources) => loadMarketsOneByOne(sources, tickers)));
  const markets = groups.flat();
  return SOURCES.map((source) => markets.find((market) => market.source === source));
}

/* #####################################################################
   ⑤ 代號清單：從 index.html 的 COMPANIES 讀，或由指令參數指定
   ##################################################################### */

/* 字串的三種寫法：'…'、"…"、`…`（下面好幾個地方要用，所以先寫成一份） */
const STRING = /'(?:\\.|[^'\\\n])*'|"(?:\\.|[^"\\\n])*"|`(?:\\.|[^`\\])*`/;
const ANY_STRING = new RegExp(STRING.source, 'g');
const STRING_COMMENT_OR_BRACE = new RegExp(`${STRING.source}|\\/\\*[\\s\\S]*?\\*\\/|\\/\\/[^\\n]*|[{}]`, 'g');

/* 「ticker: 值」的寫法。
   • 欄位名稱可以加引號：ticker: '3260'、"ticker": "3260"、'ticker': '3260' 都算
   • 值可以是字串，也可以是沒加引號的數字（ticker: 2454）
   • 最後一段「或者是任何字串」的作用是把其他字串整個跳過，
     這樣字串「裡面」剛好出現 ticker: 字樣（例如產品說明）就不會被誤認 */
const TICKER_ENTRY = new RegExp(
  `(?:\\bticker\\b|'ticker'|"ticker")\\s*:\\s*(?:(${STRING.source})|([^\\s,}\\]]*))|${STRING.source}`,
  'g',
);

/* 這個位置是不是在註解裡面？（看它前面的文字就能判斷）
   • 區塊註解：往前找最近的「開頭」和「結尾」記號，開頭比較近就代表註解還沒結束
   • 行註解：同一行的前面有 //（字串裡的 // 不算，例如網址） */
function isInsideComment(text, index) {
  const before = text.slice(0, index);
  if (before.lastIndexOf('/*') > before.lastIndexOf('*/')) return true;
  const sameLine = before.slice(before.lastIndexOf('\n') + 1);
  return sameLine.replace(ANY_STRING, '').includes('//');
}

/* 找出真正的「const COMPANIES = {」從哪裡開始；找不到回傳 -1。
   寫在註解裡的不算：有人會把舊版設定整段註解起來留著備份，不能讀到那一份。 */
function findCompaniesStart(html) {
  for (const match of html.matchAll(/\bconst\s+COMPANIES\s*=\s*\{/g)) {
    if (!isInsideComment(html, match.index)) return match.index;
  }
  return -1;
}

/* 切出「const COMPANIES = { … }」這一段，並順手拿掉註解（被註解掉的公司就不會被抓到）。
   做法：一小段一小段往後讀，每一段是「字串」、「註解」或「大括號」其中一種。
     • 字串：原樣保留。字串裡的 //（例如網址）或大括號都不算數
     • 註解：丟掉
     • 大括號：用來數層數，數回 0 就是設定區的結尾 */
function readCompaniesBlock(html) {
  const start = findCompaniesStart(html);
  if (start === -1) return null;

  const code = html.slice(start);
  let kept = '';
  let position = 0;
  let depth = 0;
  for (const match of code.matchAll(STRING_COMMENT_OR_BRACE)) {
    const piece = match[0];
    const isComment = piece.startsWith('//') || piece.startsWith('/*');
    kept += code.slice(position, match.index);
    if (!isComment) kept += piece;
    position = match.index + piece.length;

    if (piece === '{') depth += 1;
    if (piece === '}') depth -= 1;
    if (piece === '}' && depth === 0) return kept;
  }
  return kept + code.slice(position);
}

/* 回傳 { tickers: 排序好且不重複的代號, invalid: 填錯的內容（原樣） }。
   • ticker 留空（非上市櫃公司）會直接略過
   • 代號要寫得一模一樣才算數：前後多了空格、英文字母用小寫都列進 invalid，
     由主流程印出警告，不會悄悄略過，也不會自作主張幫忙改 */
export function readTickersFromPage(html) {
  const block = readCompaniesBlock(html);
  if (block === null) throw new Error('在 index.html 裡找不到「const COMPANIES = {」設定區（寫在註解裡的不算）');

  const tickers = new Set();
  const invalid = [];
  for (const [, quotedValue, bareValue] of block.matchAll(TICKER_ENTRY)) {
    if (quotedValue === undefined && bareValue === undefined) continue;   // 這是一般的字串，不是 ticker
    const text = quotedValue !== undefined ? quotedValue.slice(1, -1) : bareValue;
    if (text === '') continue;
    if (TICKER_PATTERN.test(text)) tickers.add(text);
    else invalid.push(text);
  }
  return { tickers: [...tickers].sort(), invalid };
}

/* 填錯的 ticker → 一句說明哪裡不對、該怎麼改的警告 */
function describeInvalidTicker(text) {
  const corrected = text.replace(/\s/g, '').toUpperCase();
  if (!TICKER_PATTERN.test(corrected)) {
    return `index.html 的 ticker「${text}」不像股票代號（應為 4～6 碼，例如 3260），已略過`;
  }
  const problems = [];
  if (/\s/.test(text)) problems.push('含有空格');
  if (/[a-z]/.test(text)) problems.push('英文字母要大寫');
  return `index.html 的 ticker「${text}」${problems.join('、')}，這一檔沒有抓股價；請改成「${corrected}」`;
}

/* 指令參數裡的代號（測試用）：有任何一個不像股票代號就直接報錯，避免打錯字卻沒發現 */
function readTickersFromArguments(args) {
  const tickers = args.map((arg) => arg.trim().toUpperCase());
  const bad = tickers.filter((ticker) => !TICKER_PATTERN.test(ticker));
  if (bad.length) throw new Error(`不是合法的股票代號：${bad.join('、')}（應為 4～6 碼，例如 2330）`);
  return [...new Set(tickers)].sort();
}

/* 讀指令參數。- 開頭的是選項，其他的都當成股票代號。
   回傳 { tickers, write, dryRun, help }；tickers 是空的代表「正式模式」（代號取自 index.html）。 */
function readArguments(args) {
  const options = args.filter((arg) => arg.startsWith('-'));
  const known = ['--write', '--dry-run', '--help', '-h'];
  const unknown = options.filter((option) => !known.includes(option));
  if (unknown.length) throw new Error(`看不懂的參數：${unknown.join('、')}`);

  const write = options.includes('--write');
  const dryRun = options.includes('--dry-run');
  const help = options.includes('--help') || options.includes('-h');
  if (write && dryRun) throw new Error('--write（要寫檔）和 --dry-run（不寫檔）不能一起用');

  const tickers = readTickersFromArguments(args.filter((arg) => !arg.startsWith('-')));
  return { tickers, write, dryRun, help };
}

/* #####################################################################
   ⑥ 合併：新資料可用就用新的，否則沿用舊的
   ##################################################################### */

/* 舊資料至少要有一個正常的價格，才值得沿用 */
function isUsableQuote(quote) {
  return isPlainObject(quote) && Number.isFinite(quote.close);
}

/* 依優先順序（上市 → 上櫃 → 興櫃）找這個代號；抓失敗的市場直接跳過。
   回傳 { source, row, quote }（來源、原始的那一列、整理好的報價）；都找不到回傳 null。 */
function findFresh(ticker, markets) {
  for (const market of markets) {
    if (!market.ok) continue;
    const row = market.rowsByCode.get(ticker);
    if (row) return { source: market.source, row, quote: market.source.toQuote(row) };
  }
  return null;
}

/* 新抓到的資料為什麼不能用？可以用就回傳空字串。today 是台北時間的今天。 */
function whyNotUsable(found, previous, markets, today) {
  if (!found) {
    const failedMarkets = markets.filter((market) => !market.ok).map((market) => market.source.market);
    if (failedMarkets.length) return `${failedMarkets.join('、')}的資料抓不到，無法確認最新價格`;
    return '上市、上櫃、興櫃都找不到這個代號，請檢查 index.html 的 ticker';
  }
  const fresh = found.quote;

  /* 日期要合理：看不懂的日期、比今天還晚的日期都不採用。
     （不擋的話，卡片上的日期會消失；一個錯誤的未來日期還會讓之後正確的資料全被當成「比較舊」） */
  if (fresh.date === null) return `${fresh.market}回傳的資料日看不懂，無法確認是哪一天的價格`;
  if (fresh.date > today) return `${fresh.market}回傳的資料日（${fresh.date}）比今天（${today}）還晚，不合理`;

  const stillTrading = whyStillTrading(found.source, found.row, fresh.date, today);
  if (stillTrading) return stillTrading;

  if (fresh.close === null) return `${fresh.market}當天沒有成交價（無成交或暫停交易）`;

  /* 保險：萬一來源給的是過期資料（日期比手上的還舊），不要拿它蓋掉比較新的。
     手上那筆的日期如果本身就不合理（看不懂，或比今天還晚），就不拿來比。 */
  const previousDate = previous && isIsoDate(previous.date) && previous.date <= today ? previous.date : null;
  if (previousDate && fresh.date < previousDate) return `${fresh.market}回傳的資料日（${fresh.date}）比現有資料還舊`;

  return '';
}

/* 決定一檔股票最後要用哪一筆資料。回傳 { quote, status, warning }
   • 新資料可用 → 用新的
   • 新資料不可用、有舊資料 → 沿用舊的，並附上原因
   • 兩邊都沒有 → 這一檔不寫進檔案（網頁會顯示「尚無股價資料」） */
function decideQuote(ticker, markets, previous, today) {
  const found = findFresh(ticker, markets);
  const problem = whyNotUsable(found, previous, markets, today);
  if (!problem) {
    const unchanged = JSON.stringify(found.quote) === JSON.stringify(previous);
    return { quote: found.quote, status: unchanged ? '無變動' : '已更新', warning: '' };
  }
  if (previous) return { quote: previous, status: '沿用舊資料', warning: problem };
  return { quote: null, status: '沒有資料', warning: problem };
}

/* 把所有代號走一遍。
   tickers 已排序，所以輸出的順序固定（JSON 會把純數字的代號依大小排在最前面）。
   不在 tickers 裡的舊資料不會被帶過來＝自動移除。
   today 是台北時間的今天（'2026-12-01'），用來檢查日期合不合理；只有測試時才會另外指定。 */
export function mergeQuotes(tickers, markets, previousQuotes, today = taipeiDate(new Date())) {
  const quotes = {};
  const rows = [];
  for (const ticker of tickers) {
    const previous = isUsableQuote(previousQuotes[ticker]) ? previousQuotes[ticker] : null;
    const decision = decideQuote(ticker, markets, previous, today);
    if (decision.quote) quotes[ticker] = decision.quote;
    rows.push({ ticker, ...decision });
  }
  const removed = Object.keys(previousQuotes).filter((ticker) => !tickers.includes(ticker));
  return { quotes, rows, removed };
}

/* 有沒有需要人來看的狀況？回傳一句一句的原因，沒有就是空的。
   只要有一項，排程的最後一步就會亮紅燈，GitHub 會寄信通知（見 .github/workflows/update-stocks.yml）：
     • 有來源試到最後都抓不到（不論這次有沒有影響到任何一檔）
     • 有股價超過 STALE_AFTER_DAYS 天沒有更新，或是沒有日期、無從判斷新舊
   這樣資料來源長期出問題時，才不會「每天都是綠燈，網頁上卻一直是好幾週前的價格」。 */
export function findAttentionReasons(markets, quotes, today) {
  const reasons = [];
  const failedMarkets = markets.filter((market) => !market.ok).map((market) => market.source.market);
  if (failedMarkets.length) reasons.push(`${failedMarkets.join('、')}的資料試了 ${attemptsAllowed(NETWORK)} 次都抓不到`);

  for (const [ticker, quote] of Object.entries(quotes)) {
    const age = daysBetween(quote.date, today);
    if (age === null || age < 0) reasons.push(`${ticker} 的股價沒有看得懂的資料日（或日期比今天還晚），無法確認新舊`);
    else if (age > STALE_AFTER_DAYS) reasons.push(`${ticker} 的股價已經 ${age} 天沒有更新（資料日 ${quote.date}）`);
  }
  return reasons;
}

/* #####################################################################
   ⑦ 讀寫 data/stocks.json
   ##################################################################### */

/* 讀舊檔。usable = false 代表沒有舊檔或內容壞了（之後一定會重新產生）。 */
function readPreviousData(file) {
  let text;
  try {
    text = fs.readFileSync(file, 'utf8');
  } catch {
    return { usable: false, quotes: {}, problem: '' };
  }
  try {
    const data = JSON.parse(text);
    if (isPlainObject(data) && isPlainObject(data.quotes)) return { usable: true, quotes: data.quotes, problem: '' };
  } catch {
    /* 落到下面一起處理 */
  }
  return { usable: false, quotes: {}, problem: '原有的 data/stocks.json 內容不是預期的格式，這次會重新產生' };
}

/* 寫檔：先寫到暫存檔再改名，就算中途被打斷也不會留下寫到一半的檔案 */
function writeData(file, quotes, now) {
  const data = {
    updatedAt: now.toISOString().replace(/\.\d{3}Z$/, 'Z'),
    source: SOURCE_NOTE,
    quotes,
  };
  fs.mkdirSync(path.dirname(file), { recursive: true });
  const temporaryFile = `${file}.tmp`;
  fs.writeFileSync(temporaryFile, `${JSON.stringify(data, null, 2)}\n`);
  fs.renameSync(temporaryFile, file);
}

/* 給提交訊息用的「資料日」文字。
   • 每一檔都是同一天 → '2026-12-01'
   • 不是同一天 → 最舊～最新，例如 '11-30～12-01'（跨年時才把年份也寫出來）
   為什麼會不同天：上市的資料隔天清晨才更新，上櫃、興櫃當天傍晚就有；沿用舊資料的那幾檔日期也會比較舊。 */
export function dataDateLabel(quotes) {
  const dates = Object.values(quotes).map((quote) => quote.date).filter(isIsoDate).sort();
  if (dates.length === 0) return '';
  const oldest = dates[0];
  const newest = dates[dates.length - 1];
  if (oldest === newest) return newest;
  const sameYear = oldest.slice(0, 4) === newest.slice(0, 4);
  return sameYear ? `${oldest.slice(5)}～${newest.slice(5)}` : `${oldest}～${newest}`;
}

/* #####################################################################
   ⑧ 報告：印出摘要表格、警告，並回報給 GitHub Actions
   ##################################################################### */

/* 中文字在終端機佔兩格寬，對齊欄位時要算進去 */
function displayWidth(text) {
  let width = 0;
  for (const character of text) width += character.codePointAt(0) > 0xff ? 2 : 1;
  return width;
}

function pad(text, width, alignRight) {
  const gap = ' '.repeat(Math.max(0, width - displayWidth(text)));
  return alignRight ? gap + text : text + gap;
}

function signed(value, digits) {
  return `${value > 0 ? '+' : ''}${value.toFixed(digits)}`;
}

const TABLE_HEADER = ['代號', '名稱', '市場', '價格', '漲跌', '漲跌幅', '資料日', '結果'];
const TABLE_ALIGN_RIGHT = [false, false, false, true, true, true, false, false];

/* 一檔股票 → 表格的一列文字（缺的欄位顯示 -） */
function tableCells(row) {
  const quote = row.quote;
  if (!quote) return [row.ticker, '-', '-', '-', '-', '-', '-', row.status];
  return [
    row.ticker,
    String(quote.name || '-'),
    String(quote.market || '-'),
    Number.isFinite(quote.close) ? quote.close.toFixed(2) : '-',
    Number.isFinite(quote.change) ? signed(quote.change, 2) : '-',
    Number.isFinite(quote.changePct) ? `${signed(quote.changePct, 2)}%` : '-',
    String(quote.date || '-'),
    row.status,
  ];
}

function printTable(rows) {
  const lines = [TABLE_HEADER, ...rows.map(tableCells)];
  const widths = TABLE_HEADER.map((_, column) => Math.max(...lines.map((cells) => displayWidth(cells[column]))));
  for (const cells of lines) {
    const padded = cells.map((cell, column) => pad(cell, widths[column], TABLE_ALIGN_RIGHT[column]));
    console.log(`  ${padded.join('  ')}`.trimEnd());
  }
}

function printMarkets(markets) {
  console.log('資料來源');
  for (const market of markets) {
    const result = market.ok ? `成功，共 ${market.total} 筆` : `失敗：${market.error}`;
    console.log(`  ${market.source.market}  ${result}`);
  }
}

/* 警告與錯誤：在 GitHub Actions 裡改用它認得的格式（::warning::、::error::），
   執行結果頁面會用黃色、紅色標出來；在自己電腦上就印一般的文字。 */
const IN_GITHUB_ACTIONS = process.env.GITHUB_ACTIONS === 'true';

/* GitHub 的這種格式裡，% 和換行有特殊意義，要先換成它規定的寫法 */
function forGitHubCommand(text) {
  return text.replaceAll('%', '%25').replaceAll('\r', '%0D').replaceAll('\n', '%0A');
}

function printWarnings(warnings) {
  for (const warning of warnings) {
    console.log(IN_GITHUB_ACTIONS ? `::warning::${forGitHubCommand(warning)}` : `警告：${warning}`);
  }
}

function printError(message) {
  console.error(IN_GITHUB_ACTIONS ? `::error::${forGitHubCommand(message)}` : `錯誤：${message}`);
}

/* 最後一行：這次到底有沒有寫檔 */
function describeOutcome({ written, willWrite, changed, testMode }) {
  if (written) return '已寫入 data/stocks.json。';
  if (willWrite) return '內容沒有變動，data/stocks.json 維持原樣。';
  if (testMode) return '測試模式：只顯示結果，沒有寫入 data/stocks.json（真的要寫入請加上 --write）。';
  const whatIf = changed ? '正式執行的話會寫入上面的新資料。' : '正式執行的話內容也不會變動。';
  return `試跑（--dry-run）：沒有寫入 data/stocks.json。${whatIf}`;
}

/* 在 GitHub Actions 裡多做兩件事（在自己電腦上執行時，這兩個環境變數不存在，會自動略過）：
   • 把三項結果交給排程後面的步驟：
       data_date         資料日（寫提交訊息用）
       needs_attention   true／false，需不需要人來看
       attention_reason  需要的話，原因是什麼（一行）
   • 把同一張表貼到該次執行的摘要頁，不用翻紀錄也看得到 */
function reportToGitHubActions({ rows, warnings, attention, headline, dataDate }) {
  if (process.env.GITHUB_OUTPUT) {
    const lines = [
      `data_date=${dataDate}`,
      `needs_attention=${attention.length ? 'true' : 'false'}`,
      `attention_reason=${attention.join('；').replace(/[\r\n]+/g, ' ')}`,
    ];
    fs.appendFileSync(process.env.GITHUB_OUTPUT, `${lines.join('\n')}\n`);
  }
  if (process.env.GITHUB_STEP_SUMMARY) {
    const lines = [
      `### 股價更新：${headline}`,
      '',
      ...(attention.length ? [`**需要檢查：${attention.join('；')}**`, ''] : []),
      `| ${TABLE_HEADER.join(' | ')} |`,
      `| ${TABLE_HEADER.map((_, column) => (TABLE_ALIGN_RIGHT[column] ? '--:' : '---')).join(' | ')} |`,
      ...rows.map((row) => `| ${tableCells(row).join(' | ')} |`),
      '',
      ...warnings.map((warning) => `- 警告：${warning}`),
      '',
    ];
    fs.appendFileSync(process.env.GITHUB_STEP_SUMMARY, lines.join('\n'));
  }
}

/* #####################################################################
   ⑨ 主流程
   回傳值是結束代碼：
     0 = 正常結束。包含「部分失敗但沿用舊資料」：抓得到的資料照樣寫入，
         需不需要人來看另外用 needs_attention 回報（見 ⑥ findAttentionReasons）
     1 = 這次什麼都沒寫，需要人來看（設定讀不到、參數打錯、全部抓不到又沒有舊資料、程式出錯）
   ##################################################################### */

async function main(args) {
  const now = new Date();
  const today = taipeiDate(now);
  const warnings = [];
  console.log(`股價更新　${now.toLocaleString('zh-TW', { timeZone: 'Asia/Taipei', hour12: false })}（台北時間）`);

  /* 1. 指令參數：決定模式，以及這次會不會寫檔
        • 正式模式（沒有指定代號）：會寫檔，除非加了 --dry-run
        • 測試模式（指定了代號）：不寫檔，除非加了 --write */
  let options;
  try {
    options = readArguments(args);
  } catch (error) {
    printError(`${error.message}。data/stocks.json 沒有被更動。`);
    console.error(USAGE);
    return 1;
  }
  if (options.help) {
    console.log(USAGE);
    return 0;
  }
  const testMode = options.tickers.length > 0;
  const willWrite = testMode ? options.write : !options.dryRun;

  /* 2. 要抓哪些代號 */
  let tickers = options.tickers;
  if (testMode) {
    console.log(`測試模式：代號來自指令參數（${tickers.join('、')}），不是 index.html`);
  } else {
    try {
      const fromPage = readTickersFromPage(fs.readFileSync(PAGE_FILE, 'utf8'));
      tickers = fromPage.tickers;
      for (const text of fromPage.invalid) warnings.push(describeInvalidTicker(text));
    } catch (error) {
      printError(`無法取得股票代號（${error.message}）。data/stocks.json 沒有被更動。`);
      return 1;
    }
  }

  /* 3. 讀舊資料。
        保險：網頁裡一個代號都沒讀到，檔案裡卻還有股價 → 多半是設定的寫法出了問題。
        這時不可以把資料清空，直接停下來請人檢查。 */
  const previous = readPreviousData(DATA_FILE);
  if (previous.problem) warnings.push(previous.problem);
  const storedCount = Object.keys(previous.quotes).length;
  if (!testMode && tickers.length === 0 && storedCount > 0) {
    printWarnings(warnings);
    printError(
      `index.html 的 COMPANIES 裡一個股票代號都沒讀到，但 data/stocks.json 還有 ${storedCount} 檔股價。`
      + '為了避免把資料清空，這次沒有寫檔。請檢查 ticker 的寫法（例如 ticker: \'3260\'）；'
      + '如果真的要全部移除，請自己把 data/stocks.json 裡的 quotes 改成 {}。',
    );
    return 1;
  }

  /* 4. 抓新資料（沒有任何代號時就不用連線） */
  if (tickers.length === 0) console.log('設定裡沒有任何股票代號，不需要連線。');
  const markets = tickers.length ? await loadAllMarkets(tickers) : [];
  if (markets.length) printMarkets(markets);
  for (const market of markets) {
    if (!market.ok) warnings.push(`${market.source.market}的資料抓不到：${market.error}`);
  }

  /* 5. 合併 */
  const merged = mergeQuotes(tickers, markets, previous.quotes, today);
  for (const row of merged.rows) {
    if (row.warning) warnings.push(`${row.ticker} ${row.status}：${row.warning}`);
  }

  /* 6. 三個來源全部失敗，手上也沒有任何舊資料可用 → 這次算失敗，不寫檔 */
  const nothingFetched = markets.length > 0 && markets.every((market) => !market.ok);
  if (nothingFetched && Object.keys(merged.quotes).length === 0) {
    printWarnings(warnings);
    printError('三個資料來源都抓不到，也沒有可沿用的舊資料。data/stocks.json 沒有被更動。');
    return 1;
  }

  /* 7. 有變動、而且這次的模式會寫檔，才寫（updatedAt 也只在這時候更新） */
  const changed = !previous.usable || JSON.stringify(merged.quotes) !== JSON.stringify(previous.quotes);
  const written = changed && willWrite;
  if (written) writeData(DATA_FILE, merged.quotes, now);

  /* 8. 報告 */
  const attention = findAttentionReasons(markets, merged.quotes, today);
  if (merged.rows.length) {
    console.log('結果');
    printTable(merged.rows);
  }
  const removedList = merged.removed.join('、');
  if (removedList && willWrite) console.log(`已移除不在設定裡的代號：${removedList}`);
  if (removedList && !willWrite && !testMode) console.log(`正式執行的話，會移除不在設定裡的代號：${removedList}`);
  printWarnings(warnings);
  if (attention.length) console.log(`需要檢查：${attention.join('；')}`);
  console.log(describeOutcome({ written, willWrite, changed, testMode }));
  reportToGitHubActions({
    rows: merged.rows,
    warnings,
    attention,
    headline: written ? '已寫入新資料' : willWrite ? '沒有變動' : '試跑，沒有寫檔',
    dataDate: dataDateLabel(merged.quotes),
  });
  return 0;
}

/* 只有「直接執行這個檔案」時才開始跑（看啟動的檔名是不是自己）；
   被測試程式 import 時不會自動執行。
   沒料到的錯誤（程式本身的問題）會印出完整訊息，並以代碼 1 結束。 */
const thisFileName = path.basename(fileURLToPath(import.meta.url));
const startedDirectly = path.basename(process.argv[1] ?? '') === thisFileName;
if (startedDirectly) {
  main(process.argv.slice(2)).then(
    (exitCode) => {
      process.exitCode = exitCode;
    },
    (error) => {
      console.error('程式發生未預期的錯誤：');
      console.error(error);
      process.exitCode = 1;
    },
  );
}
