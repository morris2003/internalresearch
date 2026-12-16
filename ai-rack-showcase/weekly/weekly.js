// 產業週報閱讀頁：點投影片放大／縮回，目錄標出目前這一頁（報告則是這一節）。沒有這支程式時頁面照樣能讀。
(() => {
  'use strict';

  /* 點一下放大，點到的位置留在畫面中央；再點一下縮回。拖曳看圖時不會觸發點擊 */
  for (const btn of document.querySelectorAll('.slide__btn')) {
    const box = btn.closest('.slide'), img = btn.querySelector('img'), sizes = img.sizes, label = btn.getAttribute('aria-label');
    btn.addEventListener('click', (e) => {
      const r = img.getBoundingClientRect();
      const fx = e.detail ? (e.clientX - r.left) / r.width : 0, fy = e.detail ? (e.clientY - r.top) / r.height : 0;
      const on = !box.classList.contains('is-zoom');
      const w = Math.round(Math.min(2400, Math.max(1100, r.width * 1.8)));
      box.style.setProperty('--zoom-w', `${w}px`);
      box.classList.toggle('is-zoom', on);
      btn.setAttribute('aria-pressed', on);
      btn.setAttribute('aria-label', on ? label.replace('放大', '縮回') : label);
      img.sizes = on ? `${w}px` : sizes;
      if (!on) return;
      box.scrollLeft = fx * box.scrollWidth - box.clientWidth / 2;
      box.scrollTop = fy * box.scrollHeight - box.clientHeight / 2;
      if (box.getBoundingClientRect().top < 60 || box.getBoundingClientRect().bottom > innerHeight) {
        scrollBy({ top: box.getBoundingClientRect().top - 64, behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
      }
    });
  }

  /* 目錄比畫面長時，讓目前這一項留在看得到的地方（只捲左欄，不動整頁） */
  const rail = document.querySelector('.intro');
  const keepVisible = (a) => {
    if (rail.scrollHeight <= rail.clientHeight + 1) return;
    const r = rail.getBoundingClientRect(), b = a.getBoundingClientRect();
    if (b.top < r.top + 60 || b.bottom > r.bottom - 60) rail.scrollTop += b.top - r.top - r.height / 2;
  };
  const links = new Map([...document.querySelectorAll('.toc a')].map((a) => [a.hash.slice(1), a]));
  if (!('IntersectionObserver' in window)) return;
  const io = new IntersectionObserver((entries) => {
    for (const en of entries) {
      if (!en.isIntersecting) continue;
      for (const a of links.values()) a.removeAttribute('aria-current');
      const a = links.get(en.target.id);
      if (a) { a.setAttribute('aria-current', 'true'); keepVisible(a); }
    }
  }, { rootMargin: '-45% 0px -50% 0px' });
  document.querySelectorAll('.page, .sec[id]').forEach((s) => io.observe(s));
})();
