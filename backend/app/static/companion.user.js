// ==UserScript==
// @name         Mercari Hunter companion
// @namespace    mercari-hunter.local
// @version      0.2.0
// @description  Gửi danh sách sản phẩm đang hiển thị trên trang tìm kiếm Mercari (do BẠN mở) tới Mercari Hunter chạy trên máy bạn. Không tự tải lại trang, không gửi request nào tới Mercari.
// @match        https://jp.mercari.com/search*
// @match        https://jp.mercari.com/*/search*
// @grant        GM_xmlhttpRequest
// @connect      127.0.0.1
// @run-at       document-idle
// ==/UserScript==

/*
 * What this script does:
 *   - Reads the listing cards already rendered on the page you opened.
 *   - POSTs them to http://127.0.0.1:__MH_PORT__ (your own computer).
 * What it deliberately does NOT do:
 *   - It never reloads the page, clicks, scrolls or calls Mercari APIs.
 *   - Do not add auto-refresh: that would be automated access to Mercari.
 */
(function () {
  'use strict';
  const ENDPOINT = 'http://127.0.0.1:__MH_PORT__/api/companion/ingest';
  const TOKEN = '__MH_TOKEN__';
  let lastSignature = '';
  let timer = null;

  const badge = document.createElement('div');
  badge.style.cssText =
    'position:fixed;right:12px;bottom:12px;z-index:99999;font:12px/1.4 system-ui,sans-serif;' +
    'background:#111;color:#fff;padding:6px 10px;border-radius:6px;opacity:.85;max-width:320px';
  badge.textContent = 'Mercari Hunter: chờ kết quả…';
  document.documentElement.appendChild(badge);

  function originalTitle(img, nameEl) {
    const alt = (img && img.getAttribute('alt')) || '';
    if (alt.endsWith('のサムネイル')) return alt;
    return (nameEl && nameEl.textContent) || alt;
  }

  function readCards() {
    const cells = document.querySelectorAll('li[data-testid="item-cell"]');
    const cards = [];
    cells.forEach((cell) => {
      const a = cell.querySelector('a[data-testid="thumbnail-link"]') || cell.querySelector('a[href]');
      if (!a) return;
      const nameEl = cell.querySelector('[data-testid="thumbnail-item-name"]');
      const priceEl = cell.querySelector('[data-testid="item-tile-price"]');
      const img = cell.querySelector('img');
      const text = cell.innerText || '';
      cards.push({
        href: a.getAttribute('href') || '',
        // Prefer the image alt ("…のサムネイル"): page translators (Google Translate) rewrite visible
        // text, but the alt keeps the original Japanese title that keyword matching needs.
        title: originalTitle(img, nameEl),
        price_text: (priceEl && priceEl.innerText) || '',
        thumbnail: img ? img.getAttribute('src') : null,
        sold: /\bSOLD\b/i.test(text) || !!cell.querySelector('[aria-label*="売り切れ"], [data-testid*="sold"]'),
      });
    });
    return cards;
  }

  function send() {
    const cards = readCards();
    if (!cards.length) return;
    const signature = location.href + '|' + cards.length + '|' + cards.slice(0, 5).map((c) => c.href).join(',');
    if (signature === lastSignature) return;
    lastSignature = signature;
    GM_xmlhttpRequest({
      method: 'POST',
      url: ENDPOINT,
      headers: { 'Content-Type': 'application/json', 'X-MH-Token': TOKEN },
      data: JSON.stringify({ search_url: location.href, captured_at: new Date().toISOString(), cards: cards.slice(0, 300) }),
      timeout: 5000,
      onload: (r) => {
        try {
          const d = JSON.parse(r.responseText);
          if (r.status >= 400) {
            badge.textContent = 'Mercari Hunter: lỗi ' + r.status + ' — ' + (d.detail || '');
            badge.style.background = '#8a1c1c';
            return;
          }
          badge.style.background = d.new_deals ? '#0b6b2f' : '#111';
          badge.textContent =
            'Mercari Hunter: ' + d.retrieved + ' tin, ' + d.new + ' mới, ' + d.new_deals + ' deal' +
            (d.warning ? ' — ' + d.warning : '');
        } catch (e) {
          badge.textContent = 'Mercari Hunter: phản hồi không hợp lệ';
        }
      },
      onerror: () => {
        badge.textContent = 'Mercari Hunter: không kết nối được 127.0.0.1:__MH_PORT__ (ứng dụng đã chạy chưa?)';
        badge.style.background = '#8a1c1c';
      },
    });
  }

  // Results render asynchronously; wait until the list is stable for 1.5 s, then send once.
  const observer = new MutationObserver(() => {
    clearTimeout(timer);
    timer = setTimeout(send, 1500);
  });
  observer.observe(document.body, { childList: true, subtree: true });
  timer = setTimeout(send, 2500);
})();
