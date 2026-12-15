// 產業週報閱讀頁：點投影片放大／縮回，目錄標出目前這一頁。沒有這支程式時頁面照樣能讀。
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

  const links = new Map([...document.querySelectorAll('.toc a')].map((a) => [a.hash.slice(1), a]));
  if (!('IntersectionObserver' in window)) return;
  const io = new IntersectionObserver((entries) => {
    for (const en of entries) {
      if (!en.isIntersecting) continue;
      for (const a of links.values()) a.removeAttribute('aria-current');
      links.get(en.target.id)?.setAttribute('aria-current', 'true');
    }
  }, { rootMargin: '-45% 0px -50% 0px' });
  document.querySelectorAll('.page').forEach((s) => io.observe(s));
})();
