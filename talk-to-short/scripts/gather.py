#!/usr/bin/env python3
"""Turn a website address and/or a folder of files into a catalog of "shots".

    gather.py --out DIR [--url URL ...] [--files PATH ...] [--excerpt FILE:LINES ...] [--max-pages 4] [--no-crawl]

A shot is a PNG (or JPG for photos and video posters) plus the text it shows.
A later step places shots on screen while the speaker talks about them.

Writes into DIR:
    catalog.json   site facts, brand colours, logo, every shot, errors, skipped
    catalog.md     one line per shot, quick to read
    shots/         the captures
    logo.png       the site's logo on a transparent background
    sheet_NN.png   contact sheets of every shot, labelled with its id

Standard library only. Needs cdp.py (next to this file) and an installed Chrome,
Edge, Brave or Chromium. ffmpeg/ffprobe are used for --files when present.

It never clicks "accept" on a consent banner: banners are hidden, not answered.
A page that fails is recorded under "errors" and the run goes on.
"""
import argparse
import base64
import json
import os
import platform
import re
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import time
from html import escape
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cdp import Browser, BrowserNotFound  # noqa: E402

VIEW_W, VIEW_H, DSF = 540, 960, 2      # every capture comes out 1080 px wide
MAX_BLOCK = 1400                        # tallest clip, CSS px at 540 wide
MAX_PAGE_H = 60000                      # never walk further down a page than this
MAX_SECTIONS = 60                       # per page
MAX_IMAGES = 30                         # per page
PAGE_BUDGET = 240                       # seconds of capture per page before giving up on the rest
LONG_SIDE = 2160                        # --files images are normalised to this
SHEET_W, SHEET_COLS, SHEET_N = 1600, 4, 12
MAX_FILES = 200

IMG_EXT = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".heic", ".heif", ".bmp", ".tif", ".tiff", ".avif"}
VID_EXT = {".mp4", ".mov", ".webm", ".m4v", ".mkv", ".avi"}
PDF_EXT = {".pdf"}
TXT_EXT = {".md", ".markdown", ".txt"}
TEXT_MAX = 6                            # excerpts made from one text file (one per section)
TEXT_LINES, TEXT_CHARS = 9, 420         # the most one excerpt holds
TEXT_W, TEXT_H = 1080, 1040             # an excerpt is drawn at the size of the top panel: shown whole, nothing cropped
FONTS = Path(__file__).resolve().parent.parent / "assets" / "fonts"

# Consent, chat and newsletter widgets that are safe to hide by name. Hidden, never answered.
KNOWN_OVERLAYS = """
#onetrust-consent-sdk,#onetrust-banner-sdk,.onetrust-pc-dark-filter,#CybotCookiebotDialog,
#CybotCookiebotDialogBodyUnderlay,#cookiebanner,#cookie-banner,#cookie-notice,#cookie-law-info-bar,
.cli-modal-backdrop,#cookieConsent,#cookie-consent,.cookie-consent,.cookie-banner,.cookie-notice,.cookie-bar,
.cc-window,.cc-banner,.cc-revoke,#cc-main,#cmpbox,#cmpbox2,.cmpboxBG,#didomi-host,#didomi-popup,
.didomi-popup-backdrop,#usercentrics-root,#usercentrics-cmp-ui,#uc-banner,.truste_overlay,.truste_box_overlay,
#truste-consent-track,#trustarc-banner-overlay,#consent_blackbar,.qc-cmp2-container,#qc-cmp2-container,
[id^="sp_message_container"],.fc-consent-root,#iubenda-cs-banner,.iubenda-cs-container,.osano-cm-window,
.osano-cm-dialog,#termly-code-snippet-support,.t-consentPrompt,#hs-eu-cookie-confirmation,#hs-banner-parent,
.klaro,#klaro,.cky-consent-container,.cky-overlay,.cky-modal,.cmplz-cookiebanner,#cmplz-cookiebanner-container,
#moove_gdpr_cookie_info_bar,#BorlabsCookieBox,.wt-cli-cookie-bar,#gdpr-cookie-message,#shopify-pc__banner,
.shopify-pc__banner__dialog,#pandectes-banner,.pd-cookie-banner-window,.sqs-cookie-banner-v2,.gdpr-cookie-banner,
.consent-banner-root,[data-testid="consent-banner"],[data-hook="consent-banner-root"],#axeptio_overlay,
#cookiescript_injected,#cookiescript_injected_wrapper,#ccc,#ccc-overlay,.cookieconsent,.eu-cookie-compliance-banner,
#sliding-popup,#intercom-container,.intercom-lightweight-app,#intercom-frame,#drift-widget,#drift-frame-controller,
#drift-frame-chat,#crisp-chatbox,.crisp-client,#hubspot-messages-iframe-container,#tidio-chat,#tidio-chat-iframe,
#chat-widget-container,#gorgias-chat-container,#shopify-chat,#dummy-chat-button-iframe,.fb_dialog,.fb-customerchat,
#fb-root,iframe#launcher,#tawk-bubble-container,.tawk-min-container,#beacon-container,#olark-wrapper,#smartsupp-widget-container,
#attentive_overlay,#attentive_creative,.privy-popup-container,#privy-container,.mc-modal,.mc-modal-bg,.mc-banner,
.pum-overlay,.klaviyo-form-version-cid_1[role="dialog"],div[aria-label="POPUP Form"],.needsclick.kl-private-reset-css-Xuajs1[role="dialog"],
.grecaptcha-badge,#wpadminbar
""".replace("\n", "")

# Runs before any page script. Stops dialogs from blocking, and hides known overlays from the first paint.
PRELOAD_JS = r"""
(() => {
  try { window.alert = () => {}; window.confirm = () => false; window.prompt = () => null; window.print = () => {}; } catch (e) {}
  try { window.addEventListener('beforeunload', e => { e.stopImmediatePropagation(); }, true); } catch (e) {}
  try {
    const s = new CSSStyleSheet();
    s.replaceSync(%s + '{display:none!important;visibility:hidden!important}');
    document.adoptedStyleSheets = [...document.adoptedStyleSheets, s];
  } catch (e) {}
})();
""" % json.dumps(KNOWN_OVERLAYS)

# Everything that runs inside the page. One object, window.__tts, so stages can be called one by one
# and a stage that fails does not take the others with it.
LIB_JS = r"""
(() => {
  if (window.__tts) return true;
  const T = window.__tts = {};
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const VW = () => document.documentElement.clientWidth || window.innerWidth || 540;
  const VH = () => window.innerHeight || 960;
  const docH = () => Math.max(document.documentElement.scrollHeight, document.body ? document.body.scrollHeight : 0,
                              document.documentElement.offsetHeight);
  const clsOf = el => { const c = el.className; return ((c && c.baseVal !== undefined ? c.baseVal : c) || '') + ' ' + (el.id || ''); };
  const squash = s => (s || '').replace(/\s+/g, ' ').trim();
  const vis = el => {
    try { return el.checkVisibility({checkOpacity: true, checkVisibilityCSS: true}); }
    catch (e) { const cs = getComputedStyle(el); return cs.display !== 'none' && cs.visibility !== 'hidden' && cs.opacity !== '0'; }
  };
  const SKIPT = new Set(['SCRIPT', 'STYLE', 'NOSCRIPT', 'TEMPLATE', 'LINK', 'META', 'HEAD', 'BR', 'TITLE', 'BASE', 'WBR']);

  // Our own rules go in a constructed stylesheet: page CSP cannot block it, and "!important" in a
  // stylesheet beats whatever inline style a page script writes later.
  const CSS = `
    [data-tts-hide],noscript{display:none!important}
    [data-tts-abs]{position:absolute!important}
    [data-tts-rel]{position:relative!important;top:auto!important;bottom:auto!important}
    [data-tts-show]{opacity:1!important;visibility:visible!important;transform:none!important;filter:none!important;clip-path:none!important}
    [data-tts-show-o]{opacity:1!important;visibility:visible!important}
    html.tts-frozen *,html.tts-frozen *::before,html.tts-frozen *::after{transition:none!important;animation-play-state:paused!important;scroll-behavior:auto!important;caret-color:transparent!important}
    html.tts-frozen *{content-visibility:visible!important}
    html.tts-iso,html.tts-iso body{background:transparent none!important}
    html.tts-iso *:not([data-tts-logo]):not([data-tts-logo] *){visibility:hidden!important}
    html.tts-iso [data-tts-logo]{visibility:visible!important}
  `;
  try { const s = new CSSStyleSheet(); s.replaceSync(CSS); document.adoptedStyleSheets = [...document.adoptedStyleSheets, s]; } catch (e) {}
  const INLINE = {
    'data-tts-hide': [['display', 'none']],
    'data-tts-abs': [['position', 'absolute']],
    'data-tts-rel': [['position', 'relative'], ['top', 'auto'], ['bottom', 'auto']],
    'data-tts-show': [['opacity', '1'], ['visibility', 'visible'], ['transform', 'none']],
    'data-tts-show-o': [['opacity', '1'], ['visibility', 'visible']],
  };
  const mark = (el, attr) => {
    try { el.setAttribute(attr, ''); } catch (e) {}
    if (el.getRootNode() !== document) for (const [k, v] of (INLINE[attr] || [])) el.style.setProperty(k, v, 'important');
  };

  // ---- colours ---------------------------------------------------------
  const colorParser = () => {
    const cv = document.createElement('canvas'); cv.width = cv.height = 1;
    const ctx = cv.getContext('2d', {willReadFrequently: true});
    const cache = new Map();
    return str => {
      if (!str) return null;
      if (cache.has(str)) return cache.get(str);
      let v = null;
      const m = /^rgba?\(\s*([\d.]+)[,\s]+([\d.]+)[,\s]+([\d.]+)(?:\s*[,\/]\s*([\d.]+%?))?\s*\)$/.exec(str);
      if (m) {
        const a = m[4] === undefined ? 1 : (m[4].endsWith('%') ? parseFloat(m[4]) / 100 : parseFloat(m[4]));
        v = {r: Math.round(+m[1]), g: Math.round(+m[2]), b: Math.round(+m[3]), a};
      } else {
        try {
          ctx.fillStyle = '#010203'; ctx.fillStyle = str;
          if (ctx.fillStyle !== '#010203' || /^#?010203$/i.test(str)) {
            ctx.clearRect(0, 0, 1, 1); ctx.fillRect(0, 0, 1, 1);
            const d = ctx.getImageData(0, 0, 1, 1).data;
            const a = d[3] / 255;
            v = a ? {r: d[0], g: d[1], b: d[2], a} : {r: 0, g: 0, b: 0, a: 0};
          }
        } catch (e) {}
      }
      cache.set(str, v); return v;
    };
  };
  const hex = c => '#' + [c.r, c.g, c.b].map(x => Math.max(0, Math.min(255, Math.round(x))).toString(16).padStart(2, '0')).join('').toUpperCase();
  const satOf = c => {
    const mx = Math.max(c.r, c.g, c.b), mn = Math.min(c.r, c.g, c.b), l = (mx + mn) / 510;
    const s = mx === mn ? 0 : (mx - mn) / 255 / (1 - Math.abs(2 * l - 1) || 1);
    return {s, l, chroma: mx - mn};
  };
  const isSat = c => { const q = satOf(c); return q.chroma >= 50 && q.s >= 0.28 && q.l >= 0.12 && q.l <= 0.88; };
  const dist = (a, b) => Math.abs(a.r - b.r) + Math.abs(a.g - b.g) + Math.abs(a.b - b.b);

  // ---- 1. load: fonts, scroll through, lazy images ---------------------
  const findScroller = () => {
    let best = null, score = 0;
    for (const el of document.querySelectorAll('body, body *')) {
      if (el.scrollHeight < el.clientHeight + 300 || el.clientHeight < VH() * 0.5) continue;
      const oy = getComputedStyle(el).overflowY;
      if (oy !== 'auto' && oy !== 'scroll' && el !== document.body) continue;
      const s = el.scrollHeight * el.clientWidth;
      if (s > score) { best = el; score = s; }
    }
    return best;
  };
  T.prep = async (o) => {
    const t0 = performance.now();
    const out = {steps: 0, lazy: 0, pending: 0, inner: false};
    try { await Promise.race([document.fonts.ready, sleep(4000)]); } catch (e) {}
    const vh = VH();
    let scroller = null;
    if (docH() <= vh + 60) { scroller = findScroller(); out.inner = !!scroller; }
    const H = () => Math.min(scroller ? scroller.scrollHeight : docH(), o.maxHeight);
    const to = y => { try { if (scroller) scroller.scrollTop = y; else window.scrollTo({top: y, left: 0, behavior: 'instant'}); } catch (e) { window.scrollTo(0, y); } };
    let y = 0;
    while (out.steps < 140 && performance.now() - t0 < 28000) {
      if (y >= H() - vh) break;
      y = Math.min(y + Math.round(vh * 0.8), H());
      to(y); await sleep(140); out.steps++;
    }
    to(H()); await sleep(250);
    const lazyFix = () => {
      for (const img of document.querySelectorAll('img')) {
        try {
          if (img.loading === 'lazy') img.loading = 'eager';
          const src = img.getAttribute('src') || '';
          const unloaded = !src || /^data:/.test(src) || (img.complete && img.naturalWidth <= 2);
          if (!unloaded) continue;
          const ds = img.getAttribute('data-src') || img.getAttribute('data-lazy-src') || img.getAttribute('data-original') || img.getAttribute('data-lazy');
          const dss = img.getAttribute('data-srcset') || img.getAttribute('data-lazy-srcset');
          if (dss && !img.getAttribute('srcset')) { img.setAttribute('srcset', dss); out.lazy++; }
          if (ds && /^(https?:|\/|\.)/.test(ds)) { img.setAttribute('src', ds); out.lazy++; }
        } catch (e) {}
      }
      for (const s of document.querySelectorAll('source[data-srcset]')) { try { if (!s.getAttribute('srcset')) s.setAttribute('srcset', s.getAttribute('data-srcset')); } catch (e) {} }
      for (const f of document.querySelectorAll('iframe[loading="lazy"]')) { try { f.loading = 'eager'; } catch (e) {} }
    };
    lazyFix();
    to(0); await sleep(450);
    lazyFix();                                   // pictures that a feed added while we were further down
    const pending = [...document.images].filter(i => !i.complete);
    out.pending = pending.length;
    if (pending.length) {
      await Promise.race([
        Promise.all(pending.map(i => new Promise(r => { i.addEventListener('load', r, {once: true}); i.addEventListener('error', r, {once: true}); }))),
        sleep(Math.max(1500, Math.min(7000, 34000 - (performance.now() - t0))))]);
    }
    out.height = docH(); out.width = VW(); out.ms = Math.round(performance.now() - t0);
    return out;
  };

  // ---- 7. site facts ----------------------------------------------------
  T.facts = () => {
    const meta = sel => { const m = document.querySelector(sel); return m ? squash(m.getAttribute('content')) : ''; };
    let status = 0;
    try { const n = performance.getEntriesByType('navigation')[0]; status = (n && n.responseStatus) || 0; } catch (e) {}
    const ld = [];
    for (const s of document.querySelectorAll('script[type="application/ld+json"]')) {
      try {
        const j = JSON.parse(s.textContent);
        const arr = Array.isArray(j) ? j : (j && j['@graph'] ? j['@graph'] : [j]);
        for (const x of arr) if (x && typeof x === 'object') ld.push(x);
      } catch (e) {}
    }
    const typeIs = (x, re) => re.test([].concat(x['@type'] || []).join(' '));
    let ldName = '', ldLogo = '';
    for (const x of ld) if (typeIs(x, /WebSite/i) && x.name && !ldName) ldName = String(x.name);
    for (const x of ld) if (typeIs(x, /Organization|LocalBusiness|Corporation|Store|Restaurant|Brand/i)) {
      if (!ldName && x.name) ldName = String(x.name);
      const l = x.logo;
      if (l && !ldLogo) ldLogo = typeof l === 'string' ? l : String(l.url || l.contentUrl || '');
    }
    try { if (ldLogo) ldLogo = new URL(ldLogo, location.href).href; } catch (e) { ldLogo = ''; }
    const headings = [];
    for (const h of document.querySelectorAll('h1, h2')) {
      const t = squash(h.innerText);
      if (t && t.length <= 200 && headings.length < 40 && vis(h)) headings.push({level: +h.tagName[1], text: t});
    }
    const icons = [];
    for (const l of document.querySelectorAll('link[rel~="icon"], link[rel~="apple-touch-icon"], link[rel~="apple-touch-icon-precomposed"]')) {
      if (l.href) icons.push({rel: l.rel, href: l.href, sizes: l.getAttribute('sizes') || '', type: l.type || ''});
    }
    const body = document.body;
    return {
      href: location.href, host: location.host, origin: location.origin, status,
      title: squash(document.title),
      description: meta('meta[name="description" i]') || meta('meta[property="og:description"]'),
      ogSite: meta('meta[property="og:site_name"]'), appName: meta('meta[name="application-name"]'),
      ldName: squash(ldName), ldLogo, theme: meta('meta[name="theme-color"]'),
      headings, icons, lang: document.documentElement.lang || '',
      textLen: body ? (body.innerText || '').length : 0,
      textHead: body ? squash((body.innerText || '').slice(0, 400)) : '',
      nodes: document.getElementsByTagName('*').length,
      challenge: !!document.querySelector('#challenge-form, #cf-challenge-running, .cf-turnstile, #px-captcha, iframe[src*="captcha" i], iframe[src*="challenges.cloudflare" i], [class*="captcha" i] iframe'),
    };
  };

  // ---- crawl candidates -------------------------------------------------
  T.links = () => {
    const out = [], seen = new Set();
    const here = location.origin + location.pathname.replace(/\/+$/, '');
    const host = location.host.replace(/^www\./, '');
    const badSeg = /^(log-?in|sign-?in|sign-?up|sign-?out|log-?out|register|account|my-account|cart|checkout|basket|bag|wishlist|privacy([-_].*)?|terms([-_].*)?|legal|cookies?([-_].*)?|.*polic(y|ies)|disclaimer|gdpr|accessibility|sitemap|search|feed|rss|wp-admin|wp-login\.php|wp-json|password|subscribe|unsubscribe|admin|cdn-cgi|imprint|impressum|challenge|auth|oauth|share)$/i;
    const badText = /^(log ?in|log ?out|sign ?in|sign ?up|register|my account|account|cart|checkout|basket|bag|privacy.*|terms.*|legal.*|cookie.*|accessibility.*|search|skip to.*|english|français|francais|español|deutsch|en|fr|es|de|it|pt|nl)$/i;
    const fileExt = /\.(pdf|zip|rar|7z|gz|docx?|xlsx?|pptx?|csv|jpe?g|png|gif|webp|avif|svg|mp4|mov|webm|mp3|wav|ics|xml|json|txt|dmg|exe|apk|pkg)$/i;
    const add = (a, zone) => {
      const raw = (a.getAttribute('href') || '').trim();
      if (!raw || /^(#|mailto:|tel:|sms:|javascript:|data:|blob:|whatsapp:)/i.test(raw)) return;
      let u; try { u = new URL(raw, location.href); } catch (e) { return; }
      if (!/^https?:$/.test(u.protocol) || u.host.replace(/^www\./, '') !== host) return;
      if (fileExt.test(u.pathname) || a.hasAttribute('download') || a.hasAttribute('hreflang')) return;
      const key = u.origin + u.pathname.replace(/\/+$/, '');
      if (key === here || seen.has(key)) return;
      const segs = u.pathname.split('/').filter(Boolean);
      if (segs.some(s => badSeg.test(s))) return;
      const text = squash(a.innerText || a.textContent || a.getAttribute('aria-label') || a.getAttribute('title') || '');
      if (badText.test(text)) return;
      seen.add(key);
      out.push({url: u.origin + u.pathname + u.search, text: text.slice(0, 60), zone, depth: segs.length});
    };
    const footSel = 'footer, [role="contentinfo"], [class*="footer" i], [id*="footer" i]';
    const navSel = 'header a[href], nav a[href], [role="navigation"] a[href], [role="banner"] a[href], [class*="nav" i] a[href], [class*="menu" i] a[href]';
    for (const a of document.querySelectorAll(navSel)) if (!a.closest(footSel)) add(a, 0);
    for (const a of document.querySelectorAll('a[href]')) if (!a.closest(footSel)) add(a, 1);
    for (const a of document.querySelectorAll('a[href]')) add(a, 2);
    return out.slice(0, 80);
  };

  // ---- 2. overlays, fixed and sticky elements --------------------------
  const CONSENT_IDC = /(cookie|consent|gdpr|ccpa|onetrust|cookiebot|didomi|usercentrics|osano|iubenda|termly|truste|trustarc|klaro|cmplz|cky-|cmpbox|privacy-?(banner|notice|bar|popup|prompt))/i;
  const CONSENT_WORDS = /\b(cookies?|consent|gdpr|tracking technologies|privacy (policy|preferences|settings|notice))\b/i;
  const CONSENT_ACTION = /\b(accept|agree|allow|decline|reject|deny|got it|ok(ay)?|understand|manage|preferences|settings|customi[sz]e|dismiss|close|continue)\b/i;
  const MODAL_IDC = /(modal|popup|pop-up|lightbox|backdrop|overlay|newsletter|subscribe|interstitial|dialog)/i;
  T.clean = () => {
    const vw = VW(), vh = VH();
    const res = {hidden: 0, unfixed: 0, unstuck: 0, what: []};
    const note = (el, why) => { if (res.what.length < 14) res.what.push(why + ':' + el.tagName.toLowerCase() + (el.id ? '#' + el.id : '') + '.' + squash(clsOf(el)).slice(0, 40)); };
    const hide = (el, why) => { mark(el, 'data-tts-hide'); res.hidden++; note(el, why); };
    const body = document.body;
    if (!body) return res;
    const totalText = (body.innerText || '').length;
    for (const d of document.querySelectorAll('dialog[open]')) { try { d.close(); } catch (e) {} hide(d, 'dialog'); }
    for (const p of document.querySelectorAll('[popover]')) { try { if (p.matches(':popover-open')) p.hidePopover(); } catch (e) {} }
    const isConsent = (el, text) => CONSENT_IDC.test(clsOf(el)) ||
      (text.length < 2500 && CONSENT_WORDS.test(text) && CONSENT_ACTION.test(text));
    const stack = [body];
    while (stack.length) {
      const el = stack.pop();
      if (el.nodeType !== 1 || SKIPT.has(el.tagName) || el.hasAttribute('data-tts-hide')) continue;
      let cs; try { cs = getComputedStyle(el); } catch (e) { continue; }
      if (cs.display === 'none') continue;
      const pos = cs.position;
      let gone = false;
      if (pos === 'fixed' && el !== body && !el.hasAttribute('data-tts-abs')) {
        const r = el.getBoundingClientRect();
        const text = el.innerText || '';
        const z = parseInt(cs.zIndex, 10) || 0;
        const visible = cs.visibility !== 'hidden' && parseFloat(cs.opacity) > 0.05 && r.width > 0 && r.height > 0;
        if (totalText > 400 && text.length > 0.5 * totalText) {
          // the whole site lives in a fixed shell: let it flow
          mark(el, 'data-tts-rel');
          for (const p of ['height', 'max-height', 'overflow']) el.style.setProperty(p, p === 'height' ? 'auto' : (p === 'overflow' ? 'visible' : 'none'), 'important');
          res.unfixed++; note(el, 'shell');
        } else if (!squash(text) && visible && r.width >= vw * 0.9 && r.height >= vh * 0.9 && z <= 0 &&
                   !el.querySelector('a, button, input, iframe') &&
                   (el.querySelector('img, video, canvas, picture') || /url\(/.test(cs.backgroundImage))) {
          // a fixed page background: keep it, stretched under the whole page
          mark(el, 'data-tts-abs');
          el.style.setProperty('height', docH() + 'px', 'important'); el.style.setProperty('top', '0', 'important');
          res.unfixed++; note(el, 'background');
        } else {
          const consent = isConsent(el, text);
          const header = !consent && visible && r.width >= vw * 0.8 && r.top <= vh * 0.15 && r.bottom > 0 &&
                         r.height >= 16 && r.height <= vh * 0.4;
          if (header) { mark(el, 'data-tts-abs'); res.unfixed++; note(el, 'header'); }
          else { hide(el, consent ? 'consent' : 'fixed'); gone = true; }
        }
      } else if (pos === 'sticky') {
        const text = (el.innerText || '').slice(0, 3000);
        if (isConsent(el, text) && text.length < 0.5 * Math.max(totalText, 1)) { hide(el, 'consent'); gone = true; }
        else if (!el.hasAttribute('data-tts-rel')) { mark(el, 'data-tts-rel'); res.unstuck++; }
      } else if (el !== body && el.tagName !== 'MAIN') {
        const idc = clsOf(el);
        const role = el.getAttribute('role');
        if (pos === 'absolute' && (role === 'dialog' || role === 'alertdialog' || el.getAttribute('aria-modal') === 'true' || MODAL_IDC.test(idc))) {
          const r = el.getBoundingClientRect();
          if ((parseInt(cs.zIndex, 10) || 0) >= 50 && r.width >= vw * 0.5 && r.height >= 80 &&
              cs.visibility !== 'hidden' && parseFloat(cs.opacity) > 0.05) { hide(el, 'modal'); gone = true; }
        } else if (CONSENT_IDC.test(idc)) {
          const text = el.innerText || '';
          if (text.length < 1500 && (totalText < 200 || text.length < totalText * 0.5) &&
              CONSENT_WORDS.test(text) && CONSENT_ACTION.test(text)) { hide(el, 'consent'); gone = true; }
        }
      }
      if (gone) continue;
      const kids = el.children;
      for (let i = kids.length - 1; i >= 0; i--) stack.push(kids[i]);
      if (el.shadowRoot) { const sk = el.shadowRoot.children; for (let i = sk.length - 1; i >= 0; i--) stack.push(sk[i]); }
    }
    // scroll locks left behind by the overlays
    for (const el of [document.documentElement, body]) {
      const cs = getComputedStyle(el);
      if (/hidden|clip/.test(cs.overflowY)) el.style.setProperty('overflow-y', 'visible', 'important');
      if (el === body && cs.position === 'fixed') {
        for (const [k, v] of [['position', 'static'], ['top', 'auto'], ['width', 'auto']]) el.style.setProperty(k, v, 'important');
      }
    }
    // a site that scrolls inside a box instead of the window: open the box
    if (docH() <= vh + 60) {
      const sc = findScroller();
      if (sc) {
        let p = sc;
        while (p && p.nodeType === 1) {
          for (const [k, v] of [['height', 'auto'], ['max-height', 'none'], ['overflow', 'visible']]) p.style.setProperty(k, v, 'important');
          p = p.parentElement;
        }
        res.opened = true;
      }
    }
    return res;
  };

  // ---- 2b. scroll-reveal content that is still invisible ----------------
  const EXCL = /(menu|dropdown|submenu|tooltip|popover|popup|modal|drawer|offcanvas|off-canvas|swiper-slide|slick-slide|carousel|slider|splide|flickity|glide__|embla|lightbox|tab-?pane|tab-?panel|accordion|collapse|toast|hover|overlay|search|loader|loading|preload|spinner|cursor|sr-only|visually-hidden|screen-reader|skip-link)/i;
  const HINT = /(aos|wow|animate|animated|animation|reveal|fade|invisible|inview|in-view|appear|sal|gsap|anim|motion|scroll|lazy|parallax|stagger|effect|transition|js-)/i;
  const HINT_ATTRS = ['data-aos', 'data-sal', 'data-animation', 'data-animate', 'data-scroll', 'data-anim', 'data-motion',
                      'data-w-id', 'data-framer-appear-id', 'data-reveal', 'data-animation-role', 'data-sr', 'data-scroll-reveal'];
  T.reveal = () => {
    const res = {revealed: 0};
    const body = document.body; if (!body) return res;
    const excluded = el => {
      if (el.closest('[aria-hidden="true"],[hidden],[inert],[role="menu"],[role="tooltip"],[role="dialog"],[role="tabpanel"]')) return true;
      let p = el, d = 0;
      while (p && p !== body && d < 4) { if (EXCL.test(clsOf(p))) return true; p = p.parentElement; d++; }
      return false;
    };
    const hinted = el => HINT.test(clsOf(el)) || HINT_ATTRS.some(a => el.hasAttribute(a)) || /opacity|visibility/.test(el.getAttribute('style') || '');
    const hasContent = el => squash(el.textContent).length >= 2 || el.matches('img,svg,video,canvas,picture') || !!el.querySelector('img,svg,video,canvas,picture');
    const stack = [body];
    while (stack.length) {
      const el = stack.pop();
      if (el.nodeType !== 1 || SKIPT.has(el.tagName) || el.hasAttribute('data-tts-hide')) continue;
      let cs; try { cs = getComputedStyle(el); } catch (e) { continue; }
      if (cs.display === 'none') continue;
      const pos = cs.position;
      if (pos !== 'fixed' && !el.hasAttribute('data-tts-show') && !el.hasAttribute('data-tts-show-o')) {
        const op = parseFloat(cs.opacity);
        const flow = pos === 'static' || pos === 'relative' || pos === 'sticky';
        if (op < 0.15) {
          const r = el.getBoundingClientRect();
          if (r.width >= 24 && r.height >= 10 && hasContent(el) && !excluded(el) && (flow || (pos === 'absolute' && hinted(el)))) {
            mark(el, flow ? 'data-tts-show' : 'data-tts-show-o'); res.revealed++;
          }
        } else if (cs.visibility === 'hidden' && el.parentElement && getComputedStyle(el.parentElement).visibility !== 'hidden') {
          const r = el.getBoundingClientRect();
          if (r.width >= 24 && r.height >= 10 && hinted(el) && hasContent(el) && !excluded(el)) {
            mark(el, flow ? 'data-tts-show' : 'data-tts-show-o'); res.revealed++;
          }
        }
      }
      const kids = el.children;
      for (let i = kids.length - 1; i >= 0; i--) stack.push(kids[i]);
    }
    return res;
  };

  // a video with no poster and nothing loaded draws as a black box: ask it for one frame
  T.videos = async () => {
    const todo = [];
    for (const v of document.querySelectorAll('video')) {
      if (todo.length >= 8) break;
      const r = v.getBoundingClientRect();
      if (r.width < 100 || r.height < 60 || v.readyState >= 2 || v.getAttribute('poster') || !vis(v)) continue;
      if (!(v.currentSrc || v.src || v.querySelector('source[src]'))) continue;
      todo.push(v);
    }
    if (!todo.length) return 0;
    let got = 0;
    await Promise.race([sleep(4500), Promise.all(todo.map(v => new Promise(res => {
      const done = () => { got++; res(); };
      v.addEventListener('loadeddata', done, {once: true}); v.addEventListener('error', res, {once: true});
      try { v.muted = true; v.preload = 'auto'; if (v.readyState === 0) v.load(); v.currentTime = 0.6; } catch (e) { res(); }
    })))]);
    return got;
  };

  T.freeze = () => {
    let n = 0;
    try {
      for (const a of document.getAnimations()) {
        try {
          const t = a.effect && a.effect.getComputedTiming();
          if (t && isFinite(t.endTime)) a.finish(); else a.pause();
          n++;
        } catch (e) { try { a.pause(); } catch (e2) {} }
      }
    } catch (e) {}
    document.documentElement.classList.add('tts-frozen');
    for (const v of document.querySelectorAll('video')) { try { v.pause(); } catch (e) {} }
    try { window.scrollTo(0, 0); } catch (e) {}
    return n;
  };

  // ---- 6. brand ---------------------------------------------------------
  T.brand = () => {
    const col = colorParser();
    const W = VW(), H = Math.min(docH(), 60000), sy = window.scrollY;
    const tally = new Map();
    const add = (c, w, capKey, cap) => {
      if (!c || c.a < 0.5 || w <= 0) return;
      const k = c.r + ',' + c.g + ',' + c.b;
      let e = tally.get(k);
      if (!e) { e = {c, w: 0, caps: {}}; tally.set(k, e); }
      const used = e.caps[capKey] || 0;
      const give = Math.min(w, cap - used);
      if (give > 0) { e.caps[capKey] = used + give; e.w += give; }
    };
    const gradStops = s => { const out = []; const re = /(rgba?\([^)]+\)|#[0-9a-f]{3,8}\b)/ig; let m; while ((m = re.exec(s)) && out.length < 3) { const c = col(m[1]); if (c) out.push(c); } return out; };
    const btnSel = 'button, [role="button"], input[type="submit"], input[type="button"], a[class*="btn" i], a[class*="button" i], a[class*="cta" i], [class*="btn-primary" i], [class*="button-primary" i], .wp-block-button__link, .sqs-block-button-element, .button';
    let n = 0;
    for (const el of document.querySelectorAll(btnSel)) {
      if (++n > 400) break;
      if (!vis(el)) continue;
      const r = el.getBoundingClientRect();
      if (r.width < 24 || r.height < 14 || r.width > W || r.height > 200) continue;
      const cs = getComputedStyle(el);
      const bg = col(cs.backgroundColor);
      const wgt = 6 + Math.min(r.width * r.height, 40000) / 5000;
      if (bg && bg.a > 0.5) add(bg, wgt, 'btn', 48);
      else if (/gradient/.test(cs.backgroundImage)) for (const g of gradStops(cs.backgroundImage)) add(g, wgt / 2, 'btn', 48);
      else {
        if (parseFloat(cs.borderTopWidth) > 0) add(col(cs.borderTopColor), 3, 'btnb', 15);
        add(col(cs.color), 2, 'btnt', 10);
      }
    }
    n = 0;
    for (const a of document.querySelectorAll('a[href]')) {
      if (++n > 600) break;
      if (!vis(a)) continue;
      const c = col(getComputedStyle(a).color);
      if (!c || (c.r === 0 && c.g === 0 && c.b === 238) || (c.r === 85 && c.g === 26 && c.b === 139)) continue;
      add(c, 1, 'link', 10);
    }
    n = 0;
    for (const h of document.querySelectorAll('h1, h2, h3')) {
      if (++n > 120) break;
      if (vis(h)) add(col(getComputedStyle(h).color), 2, 'head', 12);
    }
    const tm = document.querySelector('meta[name="theme-color"]');
    if (tm) add(col(squash(tm.getAttribute('content'))), 10, 'theme', 10);

    // page background: paint every wide, opaque box onto a strip, in document order, and count rows
    const pal = [], palIdx = new Map();
    const idx = c => { const k = hex(c); if (!palIdx.has(k)) { palIdx.set(k, pal.length); pal.push({c, rows: 0}); } return palIdx.get(k); };
    let base = col(getComputedStyle(document.body).backgroundColor);
    if (!base || base.a < 0.5) base = col(getComputedStyle(document.documentElement).backgroundColor);
    if (!base || base.a < 0.5) base = {r: 255, g: 255, b: 255, a: 1};
    const strip = new Int16Array(Math.max(1, Math.ceil(H))).fill(idx(base));
    const ink = new Map();
    n = 0;
    for (const el of document.querySelectorAll('body *')) {
      if (++n > 25000) break;
      if (SKIPT.has(el.tagName) || el.hasAttribute('data-tts-hide')) continue;
      const cs = getComputedStyle(el);
      if (cs.display === 'none' || cs.visibility === 'hidden') continue;
      const bg = col(cs.backgroundColor);
      if (bg && bg.a >= 0.9) {
        const r = el.getBoundingClientRect();
        if (r.width >= W * 0.9 && r.height >= 40) {
          const i = idx(bg), a = Math.max(0, Math.floor(r.top + sy)), b = Math.min(strip.length, Math.ceil(r.bottom + sy));
          for (let y = a; y < b; y++) strip[y] = i;
        }
        if (isSat(bg) && r.width * r.height >= 15000) add(bg, Math.min(r.width * r.height / 20000, 6), 'area', 12);
      }
      // text colour, weighted by how much text sits directly in the element
      let own = 0;
      for (const t of el.childNodes) if (t.nodeType === 3) own += t.nodeValue.trim().length;
      if (own > 0) { const k = cs.color; ink.set(k, (ink.get(k) || 0) + own); }
    }
    for (let y = 0; y < strip.length; y++) pal[strip[y]].rows++;
    pal.sort((a, b) => b.rows - a.rows);
    let inkBest = null, inkW = 0;
    for (const [k, w] of ink) if (w > inkW) { const c = col(k); if (c && c.a > 0.5) { inkBest = c; inkW = w; } }

    const all = [...tally.values()].sort((a, b) => b.w - a.w);
    const sat = [];
    for (const e of all) {
      if (!isSat(e.c)) continue;
      const near = sat.find(s => dist(s.c, e.c) < 48);
      if (near) near.w += e.w; else sat.push({c: e.c, w: e.w});
    }
    sat.sort((a, b) => b.w - a.w);
    return {
      saturated: sat.slice(0, 8).map(s => ({hex: hex(s.c), w: Math.round(s.w * 10) / 10})),
      neutral: all.filter(e => !isSat(e.c)).slice(0, 6).map(e => ({hex: hex(e.c), w: Math.round(e.w * 10) / 10, btn: !!e.caps.btn})),
      bg: hex(pal[0].c), bgs: pal.slice(0, 4).map(p => ({hex: hex(p.c), rows: p.rows})),
      ink: inkBest ? hex(inkBest) : '',
    };
  };

  // ---- 3 + 4. blocks and images -----------------------------------------
  T.plan = (o) => {
    const W = VW(), sy = window.scrollY, k = W / 540;
    const H = Math.min(docH(), o.maxHeight);
    const MAXH = o.maxBlock * k, TINY = 160 * k, SMALL = 420 * k, PACK = 1000 * k;
    const body = document.body;
    const out = {W, H, fullH: docH(), tiles: [], images: [], truncated: false};
    if (!body) return out;

    // every visible text node, top to bottom
    const texts = [];
    const range = document.createRange();
    const tw = document.createTreeWalker(body, NodeFilter.SHOW_TEXT);
    const BADP = new Set(['SCRIPT', 'STYLE', 'NOSCRIPT', 'TEMPLATE', 'TEXTAREA', 'OPTION', 'SELECT', 'TITLE', 'DESC', 'IFRAME']);
    const okEl = new Map();
    let node, guard = 0;
    while ((node = tw.nextNode()) && guard++ < 60000) {
      const s = node.nodeValue;
      if (!s || !s.trim()) continue;
      const p = node.parentElement;
      if (!p || BADP.has(p.tagName)) continue;
      let ok = okEl.get(p);
      if (ok === undefined) {
        ok = vis(p) && !p.closest('[data-tts-hide]');
        if (ok) { const pr = p.getBoundingClientRect(); if (pr.width <= 2 || pr.height <= 2) ok = false; }
        okEl.set(p, ok);
      }
      if (!ok) continue;
      range.selectNodeContents(node);
      const r = range.getBoundingClientRect();
      if (r.width < 1 || r.height < 1 || r.right <= 0 || r.left >= W) continue;
      const t = r.top + sy;
      if (t >= H) continue;
      texts.push({t, b: r.bottom + sy, l: r.left, r: r.right, s: squash(s), node});
    }
    const heads = [];
    for (const h of body.querySelectorAll('h1,h2,h3,h4,h5,h6,[role="heading"]')) {
      if (!vis(h)) continue;
      const s = squash(h.innerText); if (!s || s.length > 220) continue;
      const r = h.getBoundingClientRect(); if (r.height < 1 || r.right <= 0 || r.left >= W) continue;
      heads.push({t: r.top + sy, b: r.bottom + sy, s});
    }
    heads.sort((a, b) => a.t - b.t);
    const textIn = (t, b, l, r) => {
      let s = '';
      for (const x of texts) {
        const cy = (x.t + x.b) / 2;
        if (cy < t || cy >= b) continue;
        if (l !== undefined) { const cx = (x.l + x.r) / 2; if (cx < l || cx > r) continue; }
        s += (s ? ' ' : '') + x.s;
        if (s.length > 520) break;
      }
      return s.slice(0, 500);
    };
    const headIn = (t, b) => { for (const h of heads) { const cy = (h.t + h.b) / 2; if (cy >= t && cy < b) return h.s; } return ''; };
    const headAbove = t => { let s = ''; for (const h of heads) { if (h.t < t) s = h.s; else break; } return s; };

    // media, and candidates for image shots
    const media = [];
    const cands = [];
    let count = 0;
    for (const el of body.querySelectorAll('*')) {
      if (++count > 30000) break;
      const tag = el.tagName;
      if (SKIPT.has(tag)) continue;
      const isMedia = tag === 'IMG' || tag === 'VIDEO' || tag === 'CANVAS' || tag === 'IFRAME' || tag === 'OBJECT' || tag === 'EMBED' ||
                      (tag === 'svg' && !el.ownerSVGElement);
      let bgUrl = '';
      if (!isMedia) {
        if (el.namespaceURI !== 'http://www.w3.org/1999/xhtml') continue;
        const bi = getComputedStyle(el).backgroundImage;
        if (!bi || bi.indexOf('url(') < 0) continue;
        const m = /url\(["']?(.*?)["']?\)/.exec(bi); bgUrl = m ? m[1] : '';
        if (!bgUrl) continue;
      }
      const r = el.getBoundingClientRect();
      if (r.width < 24 || r.height < 24 || r.right <= 0 || r.left >= W) continue;
      if (!vis(el) || el.closest('[data-tts-hide]')) continue;
      const t = r.top + sy, b = r.bottom + sy;
      if (t >= H) continue;
      if (isMedia || (r.width >= 100 && r.height >= 60)) media.push({t, b, pic: isMedia && tag !== 'svg' && r.width >= 120 * k && r.height >= 80 * k,
                                                                       live: tag === 'IFRAME' || tag === 'VIDEO' || tag === 'CANVAS' || tag === 'OBJECT' || tag === 'EMBED'});
      // what can be seen of it: cut by the page edge and by every box that clips its contents
      let L = Math.max(r.left, 0), R = Math.min(r.right, W), T0 = r.top, B0 = r.bottom;
      for (let p = el.parentElement, d = 0; p && p !== body && d < 14; p = p.parentElement, d++) {
        const pc = getComputedStyle(p);
        if (pc.overflowX === 'visible' && pc.overflowY === 'visible') continue;
        const pr = p.getBoundingClientRect();
        if (pc.overflowX !== 'visible') { L = Math.max(L, pr.left); R = Math.min(R, pr.right); }
        if (pc.overflowY !== 'visible') { T0 = Math.max(T0, pr.top); B0 = Math.min(B0, pr.bottom); }
      }
      const visW = R - L;
      if (visW < 300 * k || B0 - T0 < 140 * k) continue;
      let src = '', alt = '', natW = 0;
      if (tag === 'IMG') {
        if (!el.complete || el.naturalWidth < 200) continue;
        src = el.currentSrc || el.src || ''; natW = el.naturalWidth;
        alt = el.getAttribute('alt') || el.getAttribute('aria-label') || el.getAttribute('title') || '';
      } else if (bgUrl) {
        if (el === body || r.height > MAXH || squash(el.innerText) || el.querySelector('img,video,picture,iframe,canvas')) continue;
        src = bgUrl; alt = el.getAttribute('aria-label') || el.getAttribute('title') || '';
      } else continue;
      if (!src || /^data:image\/(gif|svg)/.test(src) && src.length < 400) continue;
      // words that touch the picture: over the middle they make it a backdrop, at an edge they are cut away
      let top = T0 + sy, bot = Math.min(B0 + sy, T0 + sy + MAXH);
      const h0 = bot - top, top0 = top;
      let mid = 0, over = '';
      for (const x of texts) {
        if (x.b <= top0 + 2 || x.t >= top0 + h0 - 2 || x.r <= L + 2 || x.l >= R - 2) continue;
        const pad = Math.min(40 * k, 6 + 0.6 * (x.b - x.t));    // glyphs and button shapes reach past the text box
        if (x.t >= top0 + h0 * 0.72) bot = Math.min(bot, x.t - pad);
        else if (x.b <= top0 + h0 * 0.28) top = Math.max(top, x.b + pad);
        else { mid += x.s.length; if (over.length < 200) over += (over ? ' ' : '') + x.s; }
      }
      if (mid >= 40 || bot - top < 140 * k) continue;   // a backdrop with words on it: the section shot shows it better
      if (!alt) { const fig = el.closest('figure'); const fc = fig && fig.querySelector('figcaption'); if (fc) alt = fc.innerText; }
      let heading = '', p = el.parentElement, d = 0;
      while (p && p !== body && d < 5 && !heading) {
        const h = p.querySelector('h1,h2,h3,h4,h5,h6'); if (h) heading = squash(h.innerText).slice(0, 160);
        p = p.parentElement; d++;
      }
      // in a stack of slides only one is on top: prefer the one the page marks as current
      let rank = el.closest('[aria-hidden="true"]') ? 0 : 1;
      for (let q = el, n = 0; q && q !== body && n < 4; q = q.parentElement, n++) if (/(^|[\s_-])(active|current|selected|is-selected|visible)([\s_-]|$)/i.test(clsOf(q))) { rank += 2; break; }
      cands.push({x: Math.round(L * 100) / 100, y: Math.round(top * 100) / 100, w: Math.round(visW * 100) / 100, h: Math.round((bot - top) * 100) / 100,
                  src: src.slice(0, 600), alt: squash(alt).slice(0, 300), heading: heading || headAbove(top + 4),
                  text: over, natW, rank});
    }
    cands.sort((a, b) => a.y - b.y);
    const seenSrc = new Set();
    for (const c of cands) {
      const key = c.src.replace(/[?#].*$/, '');
      if (seenSrc.has(key)) continue;
      seenSrc.add(key);
      let dup = -1;
      for (let i = 0; i < out.images.length; i++) {
        const a = out.images[i];
        const iw = Math.min(a.x + a.w, c.x + c.w) - Math.max(a.x, c.x), ih = Math.min(a.y + a.h, c.y + c.h) - Math.max(a.y, c.y);
        if (iw > 0 && ih > 0 && iw * ih > 0.6 * Math.min(a.w * a.h, c.w * c.h)) { dup = i; break; }
      }
      if (dup < 0) out.images.push(c);
      else if (c.rank > out.images[dup].rank) out.images[dup] = c;
    }

    // split the page into tiles: a full partition of [0, H], cut only at element boundaries
    const kidsOf = el => {
      const res = [];
      const add = (c, depth) => {
        if (c.nodeType !== 1 || SKIPT.has(c.tagName) || c.hasAttribute('data-tts-hide')) return;
        const cs = getComputedStyle(c);
        if (cs.display === 'none') return;
        if (cs.display === 'contents') { if (depth < 6) for (const g of c.children) add(g, depth + 1); return; }
        if (cs.position === 'fixed' || cs.visibility === 'hidden') return;
        const r = c.getBoundingClientRect();
        // a box can be shorter than what it holds (floats, fixed heights with visible overflow): count the contents
        let hh = r.height;
        if (cs.overflowY === 'visible' && c.scrollHeight > hh + 4) hh = c.scrollHeight;
        if (hh < 1 || r.width < 1) {
          if (depth < 6 && c.children.length && c.scrollHeight > 8) for (const g of c.children) add(g, depth + 1);
          return;
        }
        if (r.right <= 0 || r.left >= W) return;
        res.push({el: c, t: r.top + sy, b: r.top + hh + sy, w: r.width, flow: cs.position !== 'absolute'});
      };
      for (const c of el.children) add(c, 0);
      if (el.shadowRoot) for (const c of el.shadowRoot.children) add(c, 0);
      return res;
    };
    const bandsOf = (kids, T0, B0) => {
      let use = kids.filter(x => x.flow);
      if (!use.length) use = kids;
      use = use.map(x => ({el: x.el, w: x.w, t: Math.max(T0, Math.min(B0, x.t)), b: Math.max(T0, Math.min(B0, x.b))})).filter(x => x.b - x.t >= 1);
      use.sort((a, b) => a.t - b.t || a.b - b.b);
      const bands = [];
      for (const x of use) {
        const last = bands[bands.length - 1];
        if (last) {
          const ov = last.b - x.t;
          const tol = 0.35 * Math.min(last.b - last.t, x.b - x.t);
          if (ov > tol) { last.b = Math.max(last.b, x.b); last.els.push(x); continue; }
        }
        bands.push({t: x.t, b: x.b, els: [x]});
      }
      for (let i = 0; i < bands.length; i++) {
        bands[i].T = i === 0 ? T0 : bands[i - 1].B;
        bands[i].B = i === bands.length - 1 ? B0 : Math.round((bands[i].b + bands[i + 1].t) / 2);
        if (bands[i].B < bands[i].T) bands[i].B = bands[i].T;
      }
      return bands;
    };
    const raw = [];
    let gid = 0;
    const lead = band => {
      // the one element that makes up (nearly) all of a band, if there is one
      if (band.els.length === 1) return band.els[0];
      const bh = band.b - band.t;
      const big = band.els.filter(x => (x.b - x.t) >= 0.9 * bh && x.w >= 0.9 * W);
      return big.length === 1 ? big[0] : null;
    };
    const split = (el, T0, B0, depth, g) => {
      if (B0 - T0 <= MAXH || depth > 60) { raw.push({t: T0, b: B0, g}); return; }
      const bands = bandsOf(kidsOf(el), T0, B0);
      if (!bands.length) { raw.push({t: T0, b: B0, g}); return; }
      if (bands.length === 1) {
        const one = lead(bands[0]);
        if (one && (one.b - one.t) >= 0.5 * (B0 - T0)) split(one.el, T0, B0, depth + 1, g);
        else raw.push({t: T0, b: B0, g});
        return;
      }
      const mine = ++gid;
      for (const band of bands) {
        if (band.B - band.T < 1) continue;
        const one = lead(band);
        if (one) split(one.el, band.T, band.B, depth + 1, mine);
        else raw.push({t: band.T, b: band.B, g: mine});
      }
    };
    split(body, 0, H, 0, 0);

    // a tile that is still too tall is sliced where no line of text and no picture is crossed
    const slice = tile => {
      const h = Math.ceil(tile.b - tile.t);
      const occ = new Uint8Array(h + 2);
      const fill = (a, b) => { a = Math.max(0, Math.floor(a - tile.t) + 1); b = Math.min(h, Math.ceil(b - tile.t) - 1); for (let y = a; y < b; y++) occ[y] = 1; };
      for (const m of media) if (m.b > tile.t && m.t < tile.b && (m.b - m.t) < MAXH * 0.9) fill(m.t, m.b);
      for (const x of texts) {
        if (x.b <= tile.t || x.t >= tile.b) continue;
        if (x.b - x.t <= 44 * k) fill(x.t, x.b);
        else { try { range.selectNodeContents(x.node); for (const r of range.getClientRects()) fill(r.top + sy, r.bottom + sy); } catch (e) { fill(x.t, x.b); } }
      }
      const res = [];
      let t = tile.t, n = 0;
      while (tile.b - t > MAXH && n++ < 40) {
        const target = Math.floor(t - tile.t + MAXH), lo = Math.floor(t - tile.t + MAXH * 0.45);
        let cut = -1;
        for (let y = target; y >= lo; y--) {
          if (occ[y]) continue;
          let y2 = y; while (y2 > lo && !occ[y2 - 1]) y2--;
          cut = y - y2 > 60 * k ? y - Math.round(20 * k) : Math.round((y + y2) / 2);
          break;
        }
        if (cut < 0) cut = target;
        res.push({t, b: tile.t + cut, g: tile.g});
        t = tile.t + cut;
      }
      res.push({t, b: tile.b, g: tile.g});
      return res;
    };
    let tiles = [];
    for (const tl of raw) { if (tl.b - tl.t > MAXH) for (const s of slice(tl)) tiles.push(s); else tiles.push(tl); }

    // drop the empty, merge thin strips into a neighbour, pack small neighbours of the same parent
    const weigh = tl => {
      tl.chars = 0; tl.pic = false; tl.stuff = false;
      for (const x of texts) { const cy = (x.t + x.b) / 2; if (cy >= tl.t && cy < tl.b) { tl.chars += x.s.length; tl.stuff = true; } }
      for (const m of media) {
        const ov = Math.min(m.b, tl.b) - Math.max(m.t, tl.t);
        if (ov >= Math.min(24, (m.b - m.t) * 0.5)) { tl.stuff = true; if (m.pic && ov >= 60 * k) tl.pic = true; }
      }
      return tl;
    };
    tiles = tiles.filter(tl => tl.b - tl.t >= 8 && weigh(tl).stuff);
    const startsWithHead = tl => heads.some(h => h.t >= tl.t - 2 && h.t < tl.t + 110 * k);
    // thin, or a short band that holds little: a title over a backdrop counts, a small picture on its own does not
    const isStrip = tl => { const h = tl.b - tl.t; return h < TINY || (h < 300 * k && tl.chars < 90 && (!tl.pic || startsWithHead(tl))); };
    const merged = [];
    for (let i = 0; i < tiles.length; i++) {
      const tl = tiles[i], h = tl.b - tl.t;
      const last = merged[merged.length - 1];
      const next = tiles[i + 1];
      const adj = last && Math.abs(last.b - tl.t) < 2;
      const fits = next && Math.abs(next.t - tl.b) < 2 && (next.b - tl.t) <= MAXH;
      const strip = isStrip(tl);
      if (adj) {
        const lh = last.b - last.t, comb = tl.b - last.t;
        if (last.lead && comb <= MAXH) {                  // a strip that was waiting for what follows it
          last.b = tl.b; last.g = tl.g; last.small = h < SMALL; last.lead = strip && comb < 300 * k && fits;
          continue;
        }
        if (strip && comb <= MAXH && !startsWithHead(tl)) { last.b = tl.b; continue; }
        const pack = !strip && last.g === tl.g && last.small && h < SMALL && comb <= PACK && !(startsWithHead(tl) && lh >= PACK * 0.5);
        if (pack) { last.b = tl.b; continue; }
      }
      merged.push({t: tl.t, b: tl.b, g: tl.g, small: h < SMALL, lead: strip && !!fits});
    }
    if (merged.length > o.maxSections) { merged.length = o.maxSections; out.truncated = true; }
    for (const tl of merged) {
      const t = Math.round(tl.t), b = Math.round(tl.b);
      out.tiles.push({y: t, h: b - t, heading: headIn(t, b), context: headAbove(t), text: textIn(t, b),
                      live: media.some(m => m.live && m.b > t && m.t < b)});
    }
    const topH = Math.min(H, Math.round(960 * k));
    out.top = {y: 0, h: topH, heading: headIn(0, topH) || squash(document.title), text: textIn(0, topH)};
    return out;
  };

  // ---- 5. logo ----------------------------------------------------------
  T.logoFind = (o) => {
    const W = VW(), sy = window.scrollY, body = document.body;
    const origin = location.origin;
    const tokens = (o.tokens || []).filter(t => t.length >= 3);
    const isHome = a => {
      try {
        const u = new URL(a.getAttribute('href'), location.href);
        return u.origin === origin && /^\/?(index\.(html?|php)|home\/?|[a-z]{2}(-[a-z]{2})?\/?)?$/i.test(u.pathname);
      } catch (e) { return false; }
    };
    const LOGO = /logo/i, BRAND = /(brand|site-?title|wordmark|site-?name|header__heading|navbar-brand)/i;
    const HEADSEL = 'header, nav, [role="banner"], [class*="header" i], [id*="header" i], [class*="navbar" i], [class*="masthead" i], [class*="topbar" i]';
    const FOOTSEL = 'footer, [role="contentinfo"], [class*="footer" i], [id*="footer" i]';
    // a page wrapper whose class only mentions the word ("has-footer" on <body>) is not a header or a footer
    const docH = Math.max(document.documentElement.scrollHeight, 1);
    const inside = (el, sel) => {
      let m = el.closest(sel);
      while (m) {
        if (m === body || m === document.documentElement) return false;
        if (m.getBoundingClientRect().height <= docH * 0.6) return true;
        m = m.parentElement ? m.parentElement.closest(sel) : null;
      }
      return false;
    };
    const cands = [];
    const seen = new Set();
    for (const el of document.querySelectorAll('img, svg, [class*="logo" i], [id*="logo" i], [class*="brand" i], [class*="site-title" i]')) {
      if (seen.has(el)) continue; seen.add(el);
      const tag = el.tagName;
      if (tag === 'svg' && el.ownerSVGElement) continue;
      if (el.closest('[data-tts-hide]') || !vis(el)) continue;
      const r = el.getBoundingClientRect();
      if (r.width < 16 || r.height < 10 || r.width > W * 0.9 || r.height > 240 || r.top + sy > 700 || r.right <= 0 || r.left >= W) continue;
      let type = '', src = '', natW = 0;
      if (tag === 'IMG') {
        if (!el.complete || el.naturalWidth < 8) continue;
        type = 'img'; src = el.currentSrc || el.src || ''; natW = el.naturalWidth;
      } else if (tag === 'svg') type = 'svg';
      else {
        const cs = getComputedStyle(el);
        const m = /url\(["']?(.*?)["']?\)/.exec(cs.backgroundImage || '');
        const inner = el.querySelector('img, svg');
        if (m && !inner) { type = 'bg'; src = m[1]; }
        else if (inner) continue;
        else { const t = squash(el.innerText); if (t.length >= 2 && t.length <= 40 && el.children.length <= 3) type = 'text'; else continue; }
      }
      const own = clsOf(el) + ' ' + (el.getAttribute('alt') || '') + ' ' + (el.getAttribute('aria-label') || '') + ' ' + (el.getAttribute('title') || '') + ' ' +
                  (src && !/^data:/.test(src) ? src.split(/[?#]/)[0].split('/').pop() : '');
      let score = 0;
      if (LOGO.test(own)) score += 4; else if (BRAND.test(own)) score += 2;
      let p = el.parentElement, d = 0, anc = false;
      while (p && p !== body && d < 4) { if (LOGO.test(clsOf(p)) || BRAND.test(clsOf(p))) { anc = true; break; } p = p.parentElement; d++; }
      if (anc) score += 3;
      const a = el.closest('a[href]');
      const home = a && isHome(a);
      if (home) score += 3;
      if (inside(el, HEADSEL)) score += 2;
      if (r.top + sy < 180) score += 1;
      const low = own.toLowerCase().replace(/[^a-z0-9]+/g, '');
      if (tokens.some(t => low.includes(t))) score += 2;
      if (inside(el, FOOTSEL)) score -= 5;
      if (r.width < 28 || r.height < 16) score -= 2;
      if (type === 'svg' && r.width <= 34 && r.height <= 34 && !LOGO.test(own) && !anc) score -= 4;
      if (type === 'text') score -= 2;
      if (type === 'img' && r.width > W * 0.7 && r.height > 160) score -= 3;
      cands.push({el, type, src, natW, score, r, a: home ? a : null, own: squash(own).slice(0, 80)});
    }
    cands.sort((x, y) => y.score - x.score || (x.r.top - y.r.top));
    const best = cands[0];
    if (!best || best.score < 4) return {found: false, tried: cands.length, top: cands.slice(0, 3).map(c => c.type + ':' + c.score + ':' + c.own)};
    // capture the whole home link when it is a compact box around the mark (icon + wordmark stay together)
    let target = best.el;
    if (best.a) {
      const ar = best.a.getBoundingClientRect();
      if (ar.width >= best.r.width && ar.width <= W * 0.9 && ar.height <= 240 && ar.height >= best.r.height &&
          ar.width <= best.r.width * 3 + 40 && ar.height <= best.r.height * 2.5 + 20) target = best.a;
    }
    for (const x of document.querySelectorAll('[data-tts-logo]')) x.removeAttribute('data-tts-logo');
    target.setAttribute('data-tts-logo', '');
    const tr = target.getBoundingClientRect();
    const x = Math.max(0, tr.left), right = Math.min(W, tr.right);
    return {found: true, type: best.type, src: (best.src || '').slice(0, 500), natW: best.natW, score: best.score, own: best.own,
            whole: target !== best.el,
            rect: {x: Math.floor(x), y: Math.floor(tr.top + sy), w: Math.ceil(right - x) + 1, h: Math.ceil(tr.height) + 1}};
  };
  T.iso = on => { document.documentElement.classList.toggle('tts-iso', !!on); return true; };
  return true;
})()
"""

# Runs on a blank page: trims the logo capture, sizes it, and reads the colours we need.
LOGO_FINISH_JS = r"""
(async (isoB64, ctxB64, maxW, maxH) => {
  const load = async b64 => { const im = new Image(); im.src = 'data:image/png;base64,' + b64; await im.decode(); return im; };
  const iso = await load(isoB64);
  const w = iso.naturalWidth, h = iso.naturalHeight;
  const c = document.createElement('canvas'); c.width = w; c.height = h;
  const g = c.getContext('2d', {willReadFrequently: true});
  g.drawImage(iso, 0, 0);
  const d = g.getImageData(0, 0, w, h).data;
  let x0 = w, y0 = h, x1 = -1, y1 = -1, n = 0, sr = 0, sg = 0, sb = 0, sa = 0;
  const buckets = new Map();
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    const i = (y * w + x) * 4, a = d[i + 3];
    if (a <= 24) continue;
    n++;
    if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y;
    const wa = a / 255; sr += d[i] * wa; sg += d[i + 1] * wa; sb += d[i + 2] * wa; sa += wa;
    const mx = Math.max(d[i], d[i + 1], d[i + 2]), mn = Math.min(d[i], d[i + 1], d[i + 2]), l = (mx + mn) / 510;
    if (a > 200 && mx - mn >= 60 && l > 0.15 && l < 0.85) {
      const key = (d[i] >> 4) << 8 | (d[i + 1] >> 4) << 4 | (d[i + 2] >> 4);
      let e = buckets.get(key); if (!e) { e = [0, 0, 0, 0]; buckets.set(key, e); }
      e[0]++; e[1] += d[i]; e[2] += d[i + 1]; e[3] += d[i + 2];
    }
  }
  if (!n) return {empty: true};
  const hex = (r, g2, b) => '#' + [r, g2, b].map(v => Math.max(0, Math.min(255, Math.round(v))).toString(16).padStart(2, '0')).join('').toUpperCase();
  const med = arr => { arr.sort((a, b) => a - b); return arr[arr.length >> 1]; };
  const opaqueFrac = n / (w * h);
  let sat = '', satN = 0;
  for (const e of buckets.values()) if (e[0] > satN) { satN = e[0]; sat = hex(e[1] / e[0], e[2] / e[0], e[3] / e[0]); }
  if (satN < n * 0.04) sat = '';
  let bg = '';
  if (ctxB64) {
    try {
      const cim = await load(ctxB64);
      if (cim.naturalWidth === w && cim.naturalHeight === h) {
        const c2 = document.createElement('canvas'); c2.width = w; c2.height = h;
        const g2 = c2.getContext('2d', {willReadFrequently: true});
        g2.drawImage(cim, 0, 0);
        const e = g2.getImageData(0, 0, w, h).data;
        const R = [], G = [], B = [];
        const step = Math.max(1, Math.round(Math.sqrt(w * h / 20000)));
        for (let y = 0; y < h; y += step) for (let x = 0; x < w; x += step) {
          const i = (y * w + x) * 4;
          if (d[i + 3] < 8) { R.push(e[i]); G.push(e[i + 1]); B.push(e[i + 2]); }
        }
        if (R.length >= 12) bg = hex(med(R), med(G), med(B));
      }
    } catch (err) {}
  }
  let border = '', flat = false;
  if (opaqueFrac > 0.97) {
    const R = [], G = [], B = [];
    const push = (x, y) => { const i = (y * w + x) * 4; R.push(d[i]); G.push(d[i + 1]); B.push(d[i + 2]); };
    for (let x = 0; x < w; x += 2) { push(x, 0); push(x, h - 1); }
    for (let y = 0; y < h; y += 2) { push(0, y); push(w - 1, y); }
    const mr = med(R.slice()), mg = med(G.slice()), mb = med(B.slice());
    let dev = 0; for (let i = 0; i < R.length; i++) dev += Math.abs(R[i] - mr) + Math.abs(G[i] - mg) + Math.abs(B[i] - mb);
    flat = dev / R.length < 24;
    border = hex(mr, mg, mb);
  }
  const pad = Math.round(Math.max(x1 - x0, y1 - y0) * 0.02) + 1;
  const sx = Math.max(0, x0 - pad), sy = Math.max(0, y0 - pad);
  const sw = Math.min(w, x1 + pad + 1) - sx, sh = Math.min(h, y1 + pad + 1) - sy;
  const sc = Math.min(1, maxW / sw, maxH / sh);
  const ow = Math.max(1, Math.round(sw * sc)), oh = Math.max(1, Math.round(sh * sc));
  const o = document.createElement('canvas'); o.width = ow; o.height = oh;
  const og = o.getContext('2d'); og.imageSmoothingEnabled = true; og.imageSmoothingQuality = 'high';
  og.drawImage(c, sx, sy, sw, sh, 0, 0, ow, oh);
  return {png: o.toDataURL('image/png').split(',')[1], w: ow, h: oh, mean: hex(sr / sa, sg / sa, sb / sa),
          bg, border, flat, opaque: opaqueFrac > 0.97, opaqueFrac: Math.round(opaqueFrac * 1000) / 1000, sat};
})
"""


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------
def log(msg):
    try:
        print(msg, flush=True)
    except Exception:
        pass


def short(e, n=220):
    s = re.sub(r"\s+", " ", str(e)).strip() or e.__class__.__name__
    return s[:n]


def png_size(data):
    if len(data) >= 24 and data[:8] == b"\x89PNG\r\n\x1a\n":
        return struct.unpack(">II", data[16:24])
    return (0, 0)


def image_size(path):
    """Width and height of a PNG or JPEG without any library. (0, 0) when unknown."""
    try:
        with open(path, "rb") as f:
            head = f.read(32)
            if head[:8] == b"\x89PNG\r\n\x1a\n":
                return struct.unpack(">II", head[16:24])
            if head[:2] == b"\xff\xd8":
                f.seek(2)
                while True:
                    b = f.read(1)
                    while b and b != b"\xff":
                        b = f.read(1)
                    while b == b"\xff":
                        b = f.read(1)
                    if not b:
                        break
                    m = b[0]
                    if m in (0xD8, 0x01) or 0xD0 <= m <= 0xD7:
                        continue
                    seg = f.read(2)
                    if len(seg) < 2:
                        break
                    n = struct.unpack(">H", seg)[0]
                    if 0xC0 <= m <= 0xCF and m not in (0xC4, 0xC8, 0xCC):
                        d = f.read(5)
                        h, w = struct.unpack(">HH", d[1:5])
                        return (w, h)
                    f.seek(n - 2, 1)
    except Exception:
        pass
    return (0, 0)


def hex_rgb(h):
    h = (h or "").lstrip("#")
    if len(h) != 6:
        return (0, 0, 0)
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def luminance(h):
    out = []
    for v in hex_rgb(h):
        v /= 255.0
        out.append(v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4)
    return 0.2126 * out[0] + 0.7152 * out[1] + 0.0722 * out[2]


def contrast(a, b):
    la, lb = luminance(a), luminance(b)
    if la < lb:
        la, lb = lb, la
    return (la + 0.05) / (lb + 0.05)


def best_ink(bg, dark="#000000", light="#FFFFFF"):
    return dark if contrast(bg, dark) >= contrast(bg, light) else light


def color_dist(a, b):
    return sum(abs(x - y) for x, y in zip(hex_rgb(a), hex_rgb(b)))


def norm_url(u):
    u = u.strip()
    if not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", u):
        u = "https://" + u
    return u


def url_key(u):
    p = urlsplit(u)
    host = p.netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    return host + (p.path.rstrip("/") or "")


def url_label(u):
    p = urlsplit(u)
    host = p.netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    path = p.path.rstrip("/")
    return host + path


def clean_site_name(facts):
    host = facts.get("host", "")
    label = host.lower()
    if label.startswith("www."):
        label = label[4:]
    core = re.sub(r"[^a-z0-9]", "", label.split(".")[0])
    for k in ("ogSite", "ldName", "appName"):
        if facts.get(k):
            return facts[k][:80]
    title = facts.get("title", "")
    parts = [p.strip() for p in re.split(r"\s+[|–—·•:-]+\s+|\s*\|\s*", title) if p.strip()]
    if parts:
        def overlap(p):
            flat = re.sub(r"[^a-z0-9]", "", p.lower())
            if not flat or not core:
                return 0
            if flat in core or core in flat:
                return 3
            initials = "".join(w[0] for w in re.findall(r"[a-z0-9]+", p.lower()))
            return 2 if len(initials) >= 2 and initials == core[:len(initials)] and len(initials) >= len(core) - 1 else 0
        scored = sorted(parts, key=lambda p: (-overlap(p), len(p)))
        if overlap(scored[0]):
            return scored[0][:80]
        generic = re.compile(r"^(home|homepage|welcome|index|accueil|inicio)$", re.I)
        keep = [p for p in parts if not generic.match(p)]
        if keep:
            return (keep[-1] if generic.match(parts[0]) else keep[0])[:80]
    return label or title[:80]


def run(cmd, timeout=120):
    """Run a helper program. Returns (ok, stdout, stderr)."""
    try:
        p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
        return p.returncode == 0, p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")
    except FileNotFoundError:
        return False, "", "not installed: " + str(cmd[0])
    except subprocess.TimeoutExpired:
        return False, "", "timed out: " + str(cmd[0])
    except Exception as e:  # noqa: BLE001
        return False, "", short(e)


# ---------------------------------------------------------------------------
# browser session
# ---------------------------------------------------------------------------
# Every embedded player or widget from another site would otherwise get a process of its own (a page with
# eight video embeds cost 2.4 GB). The profile is a throwaway with nothing in it, so one process for a page
# and its frames is a fair trade. The switch replaces the one cdp.py passes, so its entries are repeated.
BROWSER_ARGS = ("--disable-features=Translate,MediaRouter,OptimizationHints,IsolateOrigins,site-per-process",
                "--disable-site-isolation-trials", "--renderer-process-limit=2")


class PageError(RuntimeError):
    pass


class Session:
    """One browser, one page, restarted if it dies."""

    def __init__(self):
        self.b = None
        self.scripts_off = False

    def get(self):
        if self.b is not None and self.b.proc.poll() is not None:
            self.close()
        if self.b is None:
            self.b = Browser(VIEW_W, VIEW_H, DSF, mobile=True, extra_args=BROWSER_ARGS)
            self._setup()
        return self.b

    def _setup(self):
        b = self.b
        try:
            ver = b.call("Browser.getVersion", timeout=15)
            ua = ver.get("userAgent", "").replace("HeadlessChrome", "Chrome")
            m = re.search(r"Chrome/(\d+)\.([\d.]+)", ua)
            if ua:
                params = {"userAgent": ua}
                if m:
                    major = m.group(1)
                    plat = {"Darwin": "macOS", "Windows": "Windows"}.get(platform.system(), "Linux")
                    params["userAgentMetadata"] = {
                        "brands": [{"brand": "Chromium", "version": major},
                                   {"brand": "Google Chrome", "version": major},
                                   {"brand": "Not_A Brand", "version": "24"}],
                        "fullVersion": m.group(1) + "." + m.group(2),
                        "platform": plat, "platformVersion": "", "architecture": "", "model": "", "mobile": False}
                try:
                    b.call("Emulation.setUserAgentOverride", params, timeout=15)
                except RuntimeError:
                    b.call("Emulation.setUserAgentOverride", {"userAgent": ua}, timeout=15)
        except Exception:  # noqa: BLE001
            pass
        try:
            b.call("Page.addScriptToEvaluateOnNewDocument", {"source": PRELOAD_JS}, timeout=15)
        except Exception:  # noqa: BLE001
            pass

    def scripts(self, on):
        """Stop (or restart) the page's own JavaScript. Our evaluate calls still run."""
        if self.b is None:
            return
        try:
            self.b.call("Emulation.setScriptExecutionDisabled", {"value": not on}, timeout=15)
            self.scripts_off = not on
        except Exception:  # noqa: BLE001
            pass

    def recover(self):
        """After a page went wrong: get back to a usable blank page, or start a new browser."""
        try:
            if self.b is None or self.b.proc.poll() is not None:
                raise RuntimeError("browser gone")
            self.scripts(True)
            self.b.transparent(False)
            try:
                self.b.call("Page.stopLoading", timeout=10)
            except Exception:  # noqa: BLE001
                pass
            navigate(self.b, "about:blank", load_timeout=8, settle=0.1)
            self.b.set_viewport(VIEW_W, VIEW_H, DSF, True)
            if self.b.eval("1+1", timeout=10) != 2:
                raise RuntimeError("page not answering")
        except Exception:  # noqa: BLE001
            self.close()

    def close(self):
        if self.b is not None:
            try:
                self.b.close()
            except Exception:  # noqa: BLE001
                pass
            self.b = None
            self.scripts_off = False


def navigate(b, url, load_timeout=25, settle=1.0):
    b.events.clear()
    try:
        res = b.call("Page.navigate", {"url": url}, timeout=40)
    except (TimeoutError, OSError) as e:
        # a dialog can hold a navigation: answer "leave" once and say what happened
        for ev in list(b.events):
            if ev.get("method") == "Page.javascriptDialogOpening":
                try:
                    b.call("Page.handleJavaScriptDialog", {"accept": True}, timeout=10)
                except Exception:  # noqa: BLE001
                    pass
        raise PageError("no answer from the server in 40 s") from e
    if res.get("errorText"):
        raise PageError(res["errorText"])
    ok = b.wait_event("Page.loadEventFired", timeout=load_timeout)
    if not ok:
        try:
            b.call("Page.stopLoading", timeout=10)
        except Exception:  # noqa: BLE001
            pass
    time.sleep(settle)
    return ok


def js(b, fn, arg=None, timeout=60):
    """Call window.__tts.<fn>(arg). Puts the library back if the page replaced itself."""
    expr = "(() => { if (!window.__tts) throw new Error('__tts_missing'); return window.__tts.%s(%s); })()" % (
        fn, "" if arg is None else json.dumps(arg))
    try:
        return b.eval(expr, timeout=timeout)
    except RuntimeError as e:
        if "__tts_missing" not in str(e):
            raise
        b.eval(LIB_JS, timeout=30)
        return b.eval(expr, timeout=timeout)


def snap(b, x, y, w, h, scale=1.0):
    """PNG bytes of a rectangle of the page (CSS px). Output is w * scale * device-scale px wide."""
    res = b.call("Page.captureScreenshot", {
        "format": "png", "captureBeyondViewport": True,
        "clip": {"x": x, "y": y, "width": w, "height": h, "scale": scale}}, timeout=90)
    return base64.b64decode(res["data"])


BLOCK_RE = re.compile(
    r"(just a moment|attention required|access denied|are you a robot|verify (that )?you are (a )?human|"
    r"checking your browser|security check|pardon our interruption|request blocked|bot detection|"
    r"unusual traffic|enable javascript and cookies|ddos protection)", re.I)


def looks_blocked(facts):
    if facts.get("textLen", 0) > 3000:
        return False
    hay = facts.get("title", "") + " " + facts.get("textHead", "")
    if BLOCK_RE.search(hay):
        return True
    return bool(facts.get("challenge")) and facts.get("textLen", 0) < 600


# ---------------------------------------------------------------------------
# one page
# ---------------------------------------------------------------------------
def capture_page(sess, url, n, out, cat, state, want_links, want_site):
    b = sess.get()
    t0 = time.time()
    deadline = t0 + PAGE_BUDGET
    page = {"n": n, "url": url, "final_url": url, "status": 0, "title": "", "height": 0, "shots": 0, "seconds": 0}
    cat["pages"].append(page)
    b.set_viewport(VIEW_W, VIEW_H, DSF, True)
    loaded = navigate(b, url)
    b.eval(LIB_JS, timeout=30)
    facts = js(b, "facts")
    if facts.get("textLen", 0) < 60 and facts.get("nodes", 0) < 60:
        time.sleep(2.5)                      # a page that draws itself after load
        facts = js(b, "facts")
    page["status"] = facts.get("status") or 0
    page["final_url"] = facts.get("href") or url
    page["title"] = facts.get("title", "")
    if not str(page["final_url"]).startswith(("http://", "https://", "file://")):
        raise PageError("did not load (ended on %s)" % str(page["final_url"])[:60])
    if page["status"] >= 400:
        raise PageError("the server answered HTTP %d" % page["status"])
    if looks_blocked(facts):
        raise PageError("the site showed a bot check or an access-denied page (not bypassed)")
    if not loaded:
        cat["errors"].append("page %d %s: still loading after 25 s, captured as it was" % (n, url))

    prep = js(b, "prep", {"maxHeight": MAX_PAGE_H}, timeout=75)
    facts = js(b, "facts")                   # titles and headings can arrive late
    page["title"] = facts.get("title", "") or page["title"]
    links = []
    if want_links:
        try:
            links = js(b, "links") or []
        except Exception as e:  # noqa: BLE001
            cat["errors"].append("page %d links: %s" % (n, short(e)))

    cleaned = js(b, "clean")
    time.sleep(0.35)
    again = js(b, "clean")                   # banners that arrive a moment later
    revealed = js(b, "reveal")
    page["hidden"] = (cleaned.get("hidden", 0) + again.get("hidden", 0))
    page["hidden_what"] = (cleaned.get("what", []) + again.get("what", []))[:14]
    page["revealed"] = revealed.get("revealed", 0)
    page["inner_scroll"] = bool(prep.get("inner"))

    brand = None
    if want_site:
        try:
            brand = js(b, "brand")
        except Exception as e:  # noqa: BLE001
            cat["errors"].append("page %d brand: %s" % (n, short(e)))

    try:
        page["video_frames"] = js(b, "videos", timeout=20) or 0
    except Exception:  # noqa: BLE001
        pass
    js(b, "freeze")
    time.sleep(0.15)
    sess.scripts(False)                      # nothing on the page moves from here on
    logo_raw = None
    try:
        plan = js(b, "plan", {"maxHeight": MAX_PAGE_H, "maxBlock": MAX_BLOCK, "maxSections": MAX_SECTIONS})
        W = plan.get("W") or VIEW_W
        scale = VIEW_W / float(W)
        page["height"] = plan.get("fullH", 0)
        if plan.get("fullH", 0) > plan.get("H", 0) + 4:
            cat["skipped"].append("page %d: only the first %d px of %d were captured" % (n, plan["H"], plan["fullH"]))
        if plan.get("truncated"):
            cat["skipped"].append("page %d: more than %d sections, the rest were left out" % (n, MAX_SECTIONS))
        label = url_label(page["final_url"])
        fails = 0

        def shoot(sid, kind, x, y, w, h, heading, text, alt="", context="", live=False):
            nonlocal fails
            if time.time() > deadline:
                raise PageError("page took longer than %d s, stopped with %d shots" % (PAGE_BUDGET, page["shots"]))
            try:
                if live:
                    # embedded players and canvases only draw when they are on screen
                    b.eval("window.scrollTo(0, %d)" % max(0, int(y - 40)), timeout=15)
                    time.sleep(0.6)
                data = snap(b, x, y, w, h, scale)
                if live:
                    b.eval("window.scrollTo(0, 0)", timeout=15)
            except (ConnectionError, OSError):
                raise
            except Exception as e:  # noqa: BLE001
                fails += 1
                cat["errors"].append("%s: capture failed: %s" % (sid, short(e)))
                if fails >= 3:
                    raise PageError("three captures failed in a row") from e
                return False
            fails = 0
            pw, ph = png_size(data)
            if not pw:
                cat["errors"].append("%s: capture came back empty" % sid)
                return False
            # a capture that is one flat colour compresses to almost nothing: do not keep it
            flat = 0.003 if (text or "").strip() else 0.012
            if len(data) < max(2500, pw * ph * flat) and kind != "top":
                cat["skipped"].append("page %d: a blank %s was left out (%s)" % (n, kind, (heading or text or "no text")[:60]))
                return False
            rel = "shots/%s.png" % sid
            (out / rel).write_bytes(data)
            cat["shots"].append({
                "id": sid, "kind": kind, "file": rel, "w": pw, "h": ph,
                "page_url": page["final_url"], "url_label": label,
                "heading": (heading or "")[:200], "text": (text or "")[:500], "alt": (alt or "")[:300], "dur": None,
                "context": (context or "")[:200], "embed": bool(live)})
            page["shots"] += 1
            return True

        top = plan.get("top")
        if top and top.get("h", 0) > 40:
            shoot("p%dt" % n, "top", 0, 0, W, top["h"], top.get("heading", ""), top.get("text", ""))
        i = 0
        for tl in plan.get("tiles", []):
            if top and tl["y"] <= 2 and abs(tl["h"] - top.get("h", 0)) <= 40:
                continue                               # the same picture as the "top" shot
            key = re.sub(r"\W+", "", tl.get("text", "").lower())
            if len(key) >= 30:
                if key in state["texts"]:
                    state["dupes"] += 1
                    continue
                state["texts"].add(key)
            i += 1
            if not shoot("p%ds%02d" % (n, i), "section", 0, tl["y"], W, tl["h"], tl.get("heading", ""), tl.get("text", ""),
                         context=tl.get("context", ""), live=bool(tl.get("live"))):
                i -= 1
        i = 0
        for im in plan.get("images", []):
            if i >= MAX_IMAGES:
                cat["skipped"].append("page %d: more than %d images, the rest were left out" % (n, MAX_IMAGES))
                break
            key = re.sub(r"[?#].*$", "", im.get("src", ""))
            if key in state["images"]:
                continue
            state["images"].add(key)
            i += 1
            if not shoot("p%di%02d" % (n, i), "image", im["x"], im["y"], im["w"], im["h"],
                         im.get("heading", ""), im.get("text", ""), im.get("alt", "")):
                i -= 1
        if want_site:
            try:
                logo_raw = grab_logo_in_place(b, facts)
            except (ConnectionError, OSError):
                raise
            except Exception as e:  # noqa: BLE001
                cat["errors"].append("logo: %s" % short(e))
    finally:
        try:
            b.transparent(False)
        except Exception:  # noqa: BLE001
            pass
        sess.scripts(True)
        page["seconds"] = round(time.time() - t0, 1)
    return {"facts": facts, "links": links, "brand": brand, "logo_raw": logo_raw, "page": page}


# ---------------------------------------------------------------------------
# logo
# ---------------------------------------------------------------------------
def name_tokens(facts):
    host = (facts.get("host") or "").lower()
    if host.startswith("www."):
        host = host[4:]
    toks = {re.sub(r"[^a-z0-9]", "", host.split(".")[0])}
    for k in ("ogSite", "ldName"):
        v = re.sub(r"[^a-z0-9]", "", (facts.get(k) or "").lower())
        if v:
            toks.add(v)
    return [t for t in toks if len(t) >= 3]


def grab_logo_in_place(b, facts):
    """Capture the header logo twice: as it sits on the page, and alone on a transparent background."""
    info = js(b, "logoFind", {"tokens": name_tokens(facts)})
    if not info or not info.get("found"):
        return {"info": info or {}}
    r = info["rect"]
    w, h = max(1.0, r["w"]), max(1.0, r["h"])
    want = 800.0                                   # twice the final width, scaled down later for clean edges
    vector = bool(re.search(r"\.svg([?#]|$)|^data:image/svg", info.get("src") or "", re.I))
    if info.get("type") == "img" and info.get("natW") and not vector:
        want = min(800.0, max(float(info["natW"]), w * DSF))
    s = want / (w * DSF)
    s = min(s, 800.0 / (h * DSF))
    s = max(0.25, min(8.0, s))
    ctx = snap(b, r["x"], r["y"], w, h, s)
    b.transparent(True)
    js(b, "iso", True)
    try:
        iso = snap(b, r["x"], r["y"], w, h, s)
    finally:
        js(b, "iso", False)
        b.transparent(False)
    return {"info": info, "iso": iso, "ctx": ctx}


def finish_logo(sess, out, cat, facts, logo_raw):
    """Trim and size the logo, pick the chip colour. Falls back to the site's icons."""
    b = sess.get()
    navigate(b, "about:blank", load_timeout=8, settle=0.1)
    site_bg = cat["brand"].get("site_bg") or "#FFFFFF"

    def finish(iso, ctx, source):
        expr = "(%s)(%s, %s, %d, %d)" % (
            LOGO_FINISH_JS, json.dumps(base64.b64encode(iso).decode()),
            json.dumps(base64.b64encode(ctx).decode()) if ctx else "null", 400, 400)
        res = b.eval(expr, timeout=60)
        if not res or res.get("empty") or not res.get("png"):
            return None
        if res["w"] < 24 or res["h"] < 8:
            return None
        (out / "logo.png").write_bytes(base64.b64decode(res["png"]))
        mean = res.get("mean") or "#808080"
        if res.get("opaque") and res.get("border"):
            chip, why = res["border"], "the logo's own background"
        elif res.get("bg"):
            chip, why = res["bg"], "sampled behind the logo in the header"
        else:
            chip, why = site_bg, "site background"
        if not res.get("opaque") and contrast(mean, chip) < 1.6:
            chip, why = best_ink(mean, "#111111", "#FFFFFF"), "picked for contrast (the header colour did not show the logo)"
        return {"file": "logo.png", "w": res["w"], "h": res["h"], "chip_bg": chip, "source": source,
                "chip_bg_from": why, "transparent": not res.get("opaque"), "logo_color": res.get("sat") or ""}

    info = (logo_raw or {}).get("info") or {}
    if not info.get("found"):
        top = "; ".join(info.get("top") or [])
        cat["logo_note"] = "no logo recognised in the page header" + (" (best guesses: %s)" % top[:200] if top else "")
    if logo_raw and logo_raw.get("iso"):
        kind = {"img": "header image", "svg": "header inline svg", "bg": "header background image",
                "text": "header text"}.get(info.get("type"), "header")
        src = info.get("src") or ""
        source = kind + (": " + src if src and not src.startswith("data:") else "")
        try:
            done = finish(logo_raw["iso"], logo_raw.get("ctx"), source[:300])
            if done:
                return done
        except Exception as e:  # noqa: BLE001
            cat["errors"].append("logo (header): %s" % short(e))
        cat.setdefault("logo_note", "the header logo could not be captured")

    # no usable header logo: the organisation logo from the page data, then the icons
    cands = []
    if facts.get("ldLogo"):
        cands.append(("structured data logo", facts["ldLogo"]))

    def icon_px(ic):
        m = re.findall(r"(\d+)x(\d+)", ic.get("sizes", ""))
        return max((int(a) for a, _ in m), default=0)
    icons = facts.get("icons") or []
    touch = sorted([i for i in icons if "apple-touch-icon" in i.get("rel", "")], key=icon_px, reverse=True)
    other = sorted([i for i in icons if "apple-touch-icon" not in i.get("rel", "") and "mask-icon" not in i.get("rel", "")],
                   key=lambda i: (i.get("type") == "image/svg+xml" or i.get("href", "").endswith(".svg"), icon_px(i)), reverse=True)
    cands += [("apple-touch-icon", i["href"]) for i in touch[:2]]
    cands += [("icon link", i["href"]) for i in other[:2]]
    if facts.get("origin", "").startswith("http"):
        cands.append(("apple-touch-icon", facts["origin"] + "/apple-touch-icon.png"))
        cands.append(("favicon", facts["origin"] + "/favicon.ico"))
    seen = set()
    b.transparent(True)
    try:
        for label, href in cands:
            if not href or href in seen or not href.startswith(("http://", "https://")):
                continue
            seen.add(href)
            try:
                r = b.eval("""(async (src) => {
                    document.documentElement.style.background = 'transparent';
                    document.body.style.cssText = 'margin:0;background:transparent';
                    document.body.replaceChildren();
                    const im = new Image(); im.style.cssText = 'display:block;max-width:none';
                    const ok = await new Promise(res => { im.onload = () => res(true); im.onerror = () => res(false);
                                                          setTimeout(() => res(false), 8000); im.src = src; });
                    if (!ok || im.naturalWidth < 32) return null;
                    const svg = /\\.svg([?#]|$)/i.test(src) || im.naturalWidth === 0;
                    const w = svg ? 400 : Math.min(400, im.naturalWidth);
                    im.style.width = w + 'px'; im.style.height = 'auto';
                    document.body.appendChild(im);
                    await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
                    const q = im.getBoundingClientRect();
                    return {w: q.width, h: q.height, nat: im.naturalWidth};
                })(%s)""" % json.dumps(href), timeout=20)
                if not r or r["w"] < 16 or r["h"] < 16:
                    continue
                iso = snap(b, 0, 0, r["w"], min(r["h"], 800), 1.0 / DSF * (2 if r["w"] <= 200 else 1))
                done = finish(iso, None, ("%s: %s" % (label, href))[:300])
                if done:
                    if r.get("nat", 0) < 100:
                        done["source"] += " (low resolution)"
                    return done
            except (ConnectionError, OSError):
                raise
            except Exception as e:  # noqa: BLE001
                cat["errors"].append("logo (%s): %s" % (label, short(e)))
    finally:
        try:
            b.transparent(False)
        except Exception:  # noqa: BLE001
            pass
    return None


def settle_brand(cat, brand, logo):
    """Pick the accent and the short palette from what the page gave us."""
    out = cat["brand"]
    if brand:
        out["site_bg"] = brand.get("bg") or out["site_bg"]
        ink = brand.get("ink") or ""
        if not ink or contrast(ink, out["site_bg"]) < 2.0:
            ink = best_ink(out["site_bg"], "#111111", "#FFFFFF")
        out["site_ink"] = ink
    sat = (brand or {}).get("saturated") or []
    logo_color = (logo or {}).get("logo_color") or ""
    accent, why = "", ""
    if sat:
        accent, why = sat[0]["hex"], "buttons, links and headings"
        # a weak signal from the page and a clearly coloured logo: trust the logo
        if logo_color and sat[0]["w"] < 6 and color_dist(accent, logo_color) > 90:
            accent, why = logo_color, "logo colour"
    elif logo_color:
        accent, why = logo_color, "logo colour"
    else:
        neutral = [x for x in ((brand or {}).get("neutral") or []) if x.get("btn") and color_dist(x["hex"], out["site_bg"]) > 120]
        if neutral:
            accent, why = neutral[0]["hex"], "button colour (the site uses no saturated colour)"
        else:
            accent, why = out["site_ink"], "text colour (the site uses no saturated colour)"
    out["accent"] = accent
    out["accent_ink"] = best_ink(accent)
    out["accent_from"] = why
    pal = [accent]
    for x in sat[1:] + ([{"hex": logo_color}] if logo_color else []):
        if len(pal) >= 4:
            break
        if all(color_dist(x["hex"], p) >= 60 for p in pal):
            pal.append(x["hex"])
    for extra in (out["site_bg"], out["site_ink"]):
        if all(color_dist(extra, p) >= 24 for p in pal):
            pal.append(extra)
    out["palette"] = pal[:6]


# ---------------------------------------------------------------------------
# a whole site
# ---------------------------------------------------------------------------
def gather_site(sess, args, out, cat):
    queue = []
    keys = set()
    for u in args.url:
        u = norm_url(u)
        if url_key(u) not in keys:
            keys.add(url_key(u))
            queue.append(u)
    total = len(queue) if args.no_crawl else max(len(queue), args.max_pages)
    state = {"texts": set(), "images": set(), "dupes": 0}
    site_done = False
    links_done = args.no_crawl
    i = 0
    while i < len(queue):
        url = queue[i]
        i += 1
        log("page %d/%d  %s" % (i, max(total, len(queue)) if not links_done else len(queue), url))
        res = None
        try:
            res = capture_page(sess, url, i, out, cat, state, want_links=not links_done, want_site=not site_done)
        except BrowserNotFound:
            raise
        except Exception as e:  # noqa: BLE001
            cat["errors"].append("page %d %s: %s" % (i, url, short(e)))
            if cat["pages"] and cat["pages"][-1].get("n") == i:
                cat["pages"][-1]["error"] = short(e)
            log("   failed: %s" % short(e))
            sess.recover()
            continue
        page = res["page"]
        log("   %d shots, %d px tall, %.0f s  (hid %d overlays, showed %d hidden blocks)" % (
            page["shots"], page["height"], page["seconds"], page.get("hidden", 0), page.get("revealed", 0)))
        if not links_done:
            links_done = True
            for l in sorted(res["links"], key=lambda l: l.get("zone", 9)):
                if len(queue) >= total:
                    break
                k = url_key(l["url"])
                if k in keys:
                    continue
                keys.add(k)
                queue.append(l["url"])
            # the pages this run will not open: listed in the catalog so the right ones can be asked for by --url
            cat["other_pages"] = [{"url": l["url"], "text": l.get("text", "")} for l in res["links"]
                                  if url_key(l["url"]) not in keys][:40]
        if not site_done:
            site_done = True
            facts = res["facts"]
            host = (facts.get("host") or urlsplit(page["final_url"]).netloc).lower()
            cat["site"] = {
                "name": clean_site_name(facts), "host": host[4:] if host.startswith("www.") else host,
                "url": page["final_url"], "title": facts.get("title", ""), "description": facts.get("description", ""),
                "headings": facts.get("headings", []), "lang": facts.get("lang", "")}
            if res["brand"]:
                cat["brand"]["site_bg"] = res["brand"].get("bg") or cat["brand"]["site_bg"]
            logo = None
            try:
                logo = finish_logo(sess, out, cat, facts, res["logo_raw"])
            except BrowserNotFound:
                raise
            except Exception as e:  # noqa: BLE001
                cat["errors"].append("logo: %s" % short(e))
                sess.recover()
            cat["logo"] = logo
            settle_brand(cat, res["brand"], logo)
            if logo:
                logo.pop("logo_color", None)
    if state["dupes"]:
        cat["skipped"].append("%d sections repeated from an earlier page (header, footer) were not captured again" % state["dupes"])


# ---------------------------------------------------------------------------
# files
# ---------------------------------------------------------------------------
def probe(path):
    exe = shutil.which("ffprobe")
    if not exe:
        return {}
    ok, so, _ = run([exe, "-v", "error", "-select_streams", "v:0", "-show_entries",
                     "stream=width,height,pix_fmt,codec_name,nb_frames:stream_side_data=rotation:stream_tags=rotate:format=duration",
                     "-of", "json", str(path)], timeout=40)
    if not ok:
        return {}
    try:
        j = json.loads(so)
    except ValueError:
        return {}
    st = (j.get("streams") or [{}])[0]
    info = {"w": int(st.get("width") or 0), "h": int(st.get("height") or 0), "pix_fmt": st.get("pix_fmt") or "",
            "codec": st.get("codec_name") or ""}
    try:
        info["dur"] = float((j.get("format") or {}).get("duration"))
    except (TypeError, ValueError):
        info["dur"] = None
    rot = 0
    for sd in st.get("side_data_list") or []:
        if "rotation" in sd:
            try:
                rot = int(float(sd["rotation"]))
            except (TypeError, ValueError):
                pass
    try:
        rot = rot or int((st.get("tags") or {}).get("rotate") or 0)
    except ValueError:
        pass
    if abs(rot) % 180 == 90:
        info["w"], info["h"] = info["h"], info["w"]
    return info


def fit_filter():
    return "scale=w='min(%d,iw)':h='min(%d,ih)':force_original_aspect_ratio=decrease:flags=lanczos" % (LONG_SIDE, LONG_SIDE)


def convert_image(src, dst_stem):
    """Normalise one image. Returns (path, note) or (None, reason)."""
    ext = src.suffix.lower()
    ffmpeg = shutil.which("ffmpeg")
    info = probe(src)
    alpha = bool(re.search(r"(rgba|bgra|argb|abgr|yuva|gbrap|ya\d|pal8)", info.get("pix_fmt", "")))
    as_png = alpha or ext in (".png", ".gif", ".bmp")
    dst = dst_stem.with_suffix(".png" if as_png else ".jpg")
    mac = platform.system() == "Darwin" and shutil.which("sips")
    tried = []

    def by_sips():
        fmt = "png" if as_png else "jpeg"
        ok, so, _ = run(["sips", "-g", "pixelWidth", "-g", "pixelHeight", str(src)], timeout=40)
        dims = [int(x) for x in re.findall(r"pixel(?:Width|Height):\s*(\d+)", so)] if ok else []
        cmd = ["sips", "-s", "format", fmt]
        if dims and max(dims) > LONG_SIDE:
            cmd += ["-Z", str(LONG_SIDE)]
        ok, _, se = run(cmd + [str(src), "--out", str(dst)], timeout=90)
        if not (ok and dst.exists() and dst.stat().st_size > 0):
            tried.append("sips: " + short(se, 80))
            return False
        return True

    def by_ffmpeg():
        cmd = [ffmpeg, "-v", "error", "-y", "-i", str(src), "-map_metadata", "-1", "-frames:v", "1", "-update", "1", "-vf", fit_filter()]
        cmd += ["-pix_fmt", "rgba"] if as_png else ["-q:v", "2", "-pix_fmt", "yuvj420p"]
        ok, _, se = run(cmd + [str(dst)], timeout=90)
        if not (ok and dst.exists() and dst.stat().st_size > 0):
            tried.append("ffmpeg: " + short(se, 80))
            return False
        return True

    order = []
    if ext in (".heic", ".heif") and mac:
        order = [by_sips] + ([by_ffmpeg] if ffmpeg else [])
    else:
        order = ([by_ffmpeg] if ffmpeg else []) + ([by_sips] if mac else [])
    for fn in order:
        if fn():
            return dst, ""
    for junk in (dst_stem.with_suffix(".png"), dst_stem.with_suffix(".jpg")):
        try:
            if junk.exists():
                junk.unlink()
        except OSError:
            pass
    # no converter worked: a PNG or JPEG whose header reads as a real picture is still usable as it is
    if ext in (".png", ".jpg", ".jpeg") and image_size(src)[0] > 0:
        dst = dst_stem.with_suffix(".png" if ext == ".png" else ".jpg")
        try:
            shutil.copyfile(src, dst)
            return dst, "copied as it was, not resized (%s)" % ("; ".join(tried) or "no ffmpeg found")
        except OSError as e:
            tried.append(short(e, 80))
    return None, "; ".join(tried) or "no ffmpeg to read it (install ffmpeg)"


def fmt_dur(d):
    if not d:
        return ""
    d = int(round(d))
    return "%d:%02d" % (d // 60, d % 60)


# ---------------------------------------------------------------------------
# text files: the person's own words, drawn large. Nothing is rewritten; whole source lines only.
# ---------------------------------------------------------------------------
def md_inline(text):
    t = escape(text, quote=False)
    t = re.sub(r"`([^`]+)`", r"<code>\1</code>", t)
    t = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", t)
    t = re.sub(r"(?<![\w*])\*([^*\s][^*]*)\*(?![\w*])", r"<em>\1</em>", t)
    return re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", t)


def plain(text):
    t = re.sub(r"[`*]|^#{1,6}\s+|^>\s?", "", text.strip())
    return re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", t)


def text_blocks(lines, is_md):
    """Source lines -> [(html, text)] blocks, one per heading, list item or paragraph."""
    blocks, para, fence = [], [], False

    def flush():
        if para:
            joined = " ".join(x.strip() for x in para)
            blocks.append(("<p>%s</p>" % (md_inline(joined) if is_md else escape(joined, quote=False)), plain(joined) if is_md else joined))
            para.clear()
    for ln in lines:
        if is_md and ln.strip().startswith("```"):
            flush()
            fence = not fence
            continue
        if fence or (is_md and ln.lstrip().startswith("|")):
            flush()
            if not re.fullmatch(r"[\s|:\-]+", ln):
                blocks.append(("<pre>%s</pre>" % escape(ln.rstrip(), quote=False), ln.strip()))
            continue
        if not ln.strip():
            flush()
            continue
        m = re.match(r"^(#{1,6})\s+(.*)$", ln) if is_md else None
        if m:
            flush()
            blocks.append(("<h%d>%s</h%d>" % (min(3, len(m.group(1))), md_inline(m.group(2).strip()), min(3, len(m.group(1)))), plain(m.group(2))))
            continue
        m = re.match(r"^\s*([-*+]|\d+[.)])\s+(.*)$", ln) if is_md else None
        if m:
            flush()
            mark = "•" if m.group(1) in "-*+" else m.group(1)
            blocks.append(("<div class='li'><b>%s</b><span>%s</span></div>" % (escape(mark), md_inline(m.group(2))), "%s %s" % (m.group(1), plain(m.group(2)))))
            continue
        m = re.match(r"^\s*>\s?(.*)$", ln) if is_md else None
        if m:
            flush()
            blocks.append(("<blockquote>%s</blockquote>" % md_inline(m.group(1)), plain(m.group(1))))
            continue
        para.append(ln)
    flush()
    return blocks


def text_excerpts(lines, is_md):
    """Pick up to TEXT_MAX excerpts: [(first line number, last line number)], 1-based, one per section."""
    n, start = len(lines), 0
    if lines and lines[0].strip() == "---":                      # front matter is not something to show
        for k in range(1, n):
            if lines[k].strip() == "---":
                start = k + 1
                break
    heads = [k for k in range(start, n) if is_md and re.match(r"^#{1,6}\s+\S", lines[k])]
    if len(heads) < 2:                                           # no sections: walk the paragraphs
        heads, k = [], start
        while k < n:
            while k < n and not lines[k].strip():
                k += 1
            if k < n:
                heads.append(k)
            used = chars = 0
            while k < n and used < TEXT_LINES and chars < TEXT_CHARS:
                if lines[k].strip():
                    used += 1
                    chars += len(lines[k])
                elif used >= 4:
                    break
                k += 1
    elif heads[0] > start and any(lines[k].strip() for k in range(start, heads[0])):
        heads.insert(0, start)
    out = []
    for j, h in enumerate(heads):
        end = heads[j + 1] if j + 1 < len(heads) else n
        used = chars = 0
        last = h
        for k in range(h, end):
            if not lines[k].strip():
                if used >= 5:
                    break
                continue
            if used >= TEXT_LINES or chars + len(lines[k]) > TEXT_CHARS and used:
                break
            used, chars, last = used + 1, chars + len(lines[k]), k
        if used >= 2 or (used == 1 and not re.match(r"^#{1,6}\s", lines[h])):
            out.append((h + 1, last + 1))
    return out


TEXT_CSS = """
@font-face{font-family:Display;font-weight:700;src:url('%(d7)s')}
@font-face{font-family:Body;font-weight:500;src:url('%(b5)s')}
@font-face{font-family:Body;font-weight:700;src:url('%(b7)s')}
*{box-sizing:border-box}html,body{margin:0;background:#0E0F13}
body{width:1080px;height:1040px;overflow:hidden;padding:136px 76px 0;color:#E4E7EE;font-family:Body,system-ui,sans-serif;font-weight:500}
.file{font:500 28px/1 ui-monospace,Menlo,Consolas,monospace;color:#A9ADB8;border-bottom:2px solid #2A2D36;padding-bottom:22px;margin-bottom:34px;
      white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.doc{width:928px;font-size:54px;line-height:1.36;overflow-wrap:anywhere}
.doc>*{margin:0 0 .5em}.doc>*:last-child{margin-bottom:0}
h1,h2,h3{font-family:Display,Body,sans-serif;font-weight:700;color:#fff;line-height:1.08;letter-spacing:-.01em}
h1{font-size:1.5em}h2{font-size:1.3em}h3{font-size:1.12em}
.li{display:flex;gap:.45em}.li b{flex:none;color:#A9ADB8;font-weight:700}
strong{color:#fff;font-weight:700}em{font-style:italic}
code,pre{font-family:ui-monospace,Menlo,Consolas,monospace;font-size:.8em}
code{background:#1B1D24;padding:.08em .3em;border-radius:.25em}
pre{white-space:pre-wrap;background:#1B1D24;padding:.3em .5em;border-radius:.3em;margin-bottom:.2em}
blockquote{border-left:6px solid #3A3E4A;padding-left:.6em;color:#C3C7D1}
"""
TEXT_FIT_JS = """(async () => {
  await document.fonts.ready;
  const c = document.querySelector('.doc'), room = %d, drop = %s;
  const fits = () => c.scrollHeight <= room && c.scrollWidth <= c.clientWidth + 1;
  let kept = c.children.length, size = 54;
  for (;;) {
    size = 54; c.style.fontSize = size + 'px';
    while (!fits() && size > 36) { size -= 2; c.style.fontSize = size + 'px'; }
    if (fits() || kept <= 1 || !drop) break;
    c.lastElementChild.remove(); kept--;
  }
  await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
  return [kept, fits()];
})()"""


def draw_text(sess, out, dst, label, blocks, may_drop):
    """Draw blocks on one panel-sized screen. Returns how many blocks fitted (0 = not even at the smallest size)."""
    b = sess.get()
    uri = lambda name: (FONTS / name).resolve().as_uri()  # noqa: E731
    css = TEXT_CSS % {"d7": uri("space-grotesk-latin-700-normal.woff2"), "b5": uri("inter-latin-500-normal.woff2"),
                      "b7": uri("inter-latin-700-normal.woff2")}
    page = out / "_text.html"
    page.write_text("<!doctype html><meta charset='utf-8'><style>%s</style><div class='file'>%s</div><div class='doc'>%s</div>" % (
        css, escape(label), "".join(h for h, _ in blocks)), encoding="utf-8")
    try:
        b.set_viewport(TEXT_W, TEXT_H, 1, False)
        navigate(b, page.resolve().as_uri(), load_timeout=30, settle=0.2)
        kept, ok = b.eval(TEXT_FIT_JS % (TEXT_H - 136 - 86 - 110, "true" if may_drop else "false"), timeout=40)
        if not ok:
            return 0
        b.screenshot(dst, clip=(0, 0, TEXT_W, TEXT_H))
        return int(kept)
    finally:
        try:
            b.set_viewport(VIEW_W, VIEW_H, DSF, True)
            page.unlink()
        except Exception:  # noqa: BLE001
            pass


def line_numbers(spec):
    nums = []
    for part in spec.replace(" ", "").split(","):
        a, _, b = part.partition("-")
        nums += list(range(int(a), int(b or a) + 1))
    return nums


def gather_text(sess, f, out, cat, n, add, picked=None):
    """One text file -> excerpt shots. `picked` = exact line numbers for a single excerpt. Returns the new shot count."""
    try:
        lines = f.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError as e:
        cat["skipped"].append("%s: could not be read (%s)" % (f.name, short(e, 80)))
        return n
    is_md = f.suffix.lower() != ".txt"
    title = re.sub(r"[_-]+", " ", f.stem).strip()
    if picked:
        if min(picked) < 1 or max(picked) > len(lines):
            cat["errors"].append("%s: --excerpt lines run past the file (it has %d lines)" % (f.name, len(lines)))
            return n
        wanted, prev = [], None
        for k in picked:
            if prev is not None and k != prev + 1:
                wanted.append("")
            wanted.append(lines[k - 1])
            prev = k
        jobs = [(wanted, "lines %s" % ",".join(str(k) for k in picked) if len(picked) < 4 else "lines %d to %d" % (picked[0], picked[-1]), False)]
    else:
        spans = text_excerpts(lines, is_md)
        if len(spans) > TEXT_MAX:
            cat["skipped"].append("%s: %d more sections were not drawn (limit %d a file); name the lines to show with --excerpt \"%s:FIRST-LAST\"" % (
                f.name, len(spans) - TEXT_MAX, TEXT_MAX, f))
        jobs = [(lines[a - 1:b], "lines %d to %d" % (a, b), True) for a, b in spans[:TEXT_MAX]]
        if not jobs:
            cat["skipped"].append("%s: no text found to show" % f.name)
    for wanted, where, may_drop in jobs:
        blocks = text_blocks(wanted, is_md)
        if not blocks:
            continue
        dst = out / "shots" / ("f%02d.png" % (n + 1))
        kept = draw_text(sess, out, dst, f.name, blocks, may_drop)
        if not kept:
            cat["skipped"].append("%s, %s: too much text for one screen; name fewer lines with --excerpt" % (f.name, where))
            continue
        n += 1
        head = next((t for (h, t) in blocks[:kept] if h.startswith("<h")), "") or title
        add("text", "shots/" + dst.name, TEXT_W, TEXT_H, f, "%s (%s)" % (head, where), text=" / ".join(t for _, t in blocks[:kept]))
    return n


def gather_files(paths, out, cat, sess=None, excerpts=()):
    files = []
    out_res = out.resolve()
    # when --out is <work>/material, the working folder's own files (the recording's cut, stills, renders) are not material
    work = out_res.parent if (out_res.parent / "project.json").is_file() else None
    recordings = set()
    if work:
        try:
            proj = json.loads((work / "project.json").read_text(encoding="utf-8"))
            recordings = {str(Path(s.get("path", "")).resolve()) for s in proj.get("sources", []) if s.get("path")}
        except (OSError, ValueError):
            pass

    def ours(f):
        r = f.resolve()
        if str(r) in recordings:
            return True
        try:
            r.relative_to(out_res)
            return True
        except ValueError:
            pass
        if work:
            try:
                rel = r.relative_to(work)
            except ValueError:
                return False
            made = ("transcript", "framing", "cut", "cards", "audio", "out", "review", "log", "material")
            return len(rel.parts) == 1 and rel.name.startswith("framing") or rel.parts[0] in made
        return False
    for p in paths:
        p = Path(p).expanduser()
        if not p.exists():
            cat["errors"].append("file not found: %s" % p)
            continue
        if p.is_dir():
            for f in sorted(p.rglob("*")):
                if f.is_file() and not any(part.startswith(".") for part in f.relative_to(p).parts):
                    if not ours(f):                  # never re-read our own output or the recording
                        files.append(f)
        else:
            files.append(p)
    if len(files) > MAX_FILES:
        cat["skipped"].append("%d more files were left out (limit %d)" % (len(files) - MAX_FILES, MAX_FILES))
        files = files[:MAX_FILES]
    n = sum(1 for s in cat["shots"] if s["id"].startswith("f"))
    seen = set()
    exact = {}                                   # text file -> the line sets asked for with --excerpt
    for spec in excerpts:
        name, _, nums = spec.rpartition(":")
        ef = Path(name).expanduser()
        if not name or not re.fullmatch(r"[\d,\- ]+", nums) or not re.search(r"\d", nums):
            cat["errors"].append("--excerpt %s: write it as FILE:LINES, for example notes.md:12-18 or notes.md:3,7-9" % spec)
        elif not ef.is_file() or ef.suffix.lower() not in TXT_EXT:
            cat["errors"].append("--excerpt %s: no text file (.md, .txt) at %s" % (spec, ef))
        else:
            exact.setdefault(str(ef.resolve()), (ef, []))[1].append(line_numbers(nums))
            if not any(str(x.resolve()) == str(ef.resolve()) for x in files):
                files.append(ef)

    def add(kind, rel, w, h, src, heading, text="", dur=None, extra=None):
        shot = {"id": Path(rel).stem, "kind": kind, "file": rel, "w": int(w), "h": int(h), "page_url": "",
                "url_label": src.name, "heading": heading[:200], "text": text[:500], "alt": "", "dur": dur,
                "src": str(src.resolve())}
        if extra:
            shot.update(extra)
        cat["shots"].append(shot)

    for f in files:
        try:
            key = str(f.resolve())
            if key in seen:
                continue
            seen.add(key)
            ext = f.suffix.lower()
            title = re.sub(r"[_-]+", " ", f.stem).strip()
            if ext in IMG_EXT:
                n += 1
                dst, note = convert_image(f, out / "shots" / ("f%02d" % n))
                if not dst:
                    n -= 1
                    cat["skipped"].append("%s: could not read this image (%s)" % (f.name, note))
                    continue
                w, h = image_size(dst)
                if not w:
                    info = probe(dst)
                    w, h = info.get("w", 0), info.get("h", 0)
                add("file", "shots/" + dst.name, w, h, f, title)
                if note:
                    cat["skipped"].append("%s: %s" % (f.name, note))
            elif ext in VID_EXT:
                ffmpeg = shutil.which("ffmpeg")
                info = probe(f)
                if not ffmpeg or not info.get("w"):
                    cat["skipped"].append("%s: video not read (%s)" % (f.name, "ffmpeg and ffprobe are needed" if not ffmpeg else "no video stream found"))
                    continue
                n += 1
                dst = out / "shots" / ("f%02d.jpg" % n)
                dur = info.get("dur")
                at = min((dur or 0) * 0.25, 2.0)
                ok = False
                for t in (at, 0.0):
                    ok, _, se = run([ffmpeg, "-v", "error", "-y", "-ss", "%.3f" % t, "-i", str(f), "-map_metadata", "-1",
                                     "-frames:v", "1", "-update", "1", "-vf", fit_filter(), "-q:v", "2", "-pix_fmt", "yuvj420p",
                                     str(dst)], timeout=120)
                    ok = ok and dst.exists() and dst.stat().st_size > 0
                    if ok:
                        break
                if not ok:
                    n -= 1
                    cat["skipped"].append("%s: no poster frame could be read (%s)" % (f.name, short(se, 80)))
                    continue
                w, h = image_size(dst)
                add("video", "shots/" + dst.name, w or info["w"], h or info["h"], f, title,
                    dur=round(dur, 2) if dur else None, extra={"src_w": info["w"], "src_h": info["h"]})
            elif ext in TXT_EXT:
                if sess is None:
                    cat["skipped"].append("%s: text files need the browser to be drawn" % f.name)
                    continue
                try:
                    if key in exact:
                        for nums in exact[key][1]:
                            n = gather_text(sess, f, out, cat, n, add, nums)
                    else:
                        n = gather_text(sess, f, out, cat, n, add)
                except BrowserNotFound as e:
                    cat["skipped"].append("%s: not drawn (%s)" % (f.name, short(e, 100)))
            elif ext in PDF_EXT:
                made = pdf_pages(f, out, n)
                if not made:
                    cat["skipped"].append("%s: PDF not rendered (install poppler for pdftoppm; on a Mac Quick Look is tried too)" % f.name)
                    continue
                for dst, pageno, text, how in made:
                    n += 1
                    w, h = image_size(dst)
                    add("pdf", "shots/" + dst.name, w, h, f, "%s, page %d" % (title, pageno), text=text)
                if made[0][3] != "pdftoppm":
                    cat["skipped"].append("%s: only the first page was rendered (%s)" % (f.name, made[0][3]))
            else:
                cat["skipped"].append("%s: not an image, video, PDF or text file (.md, .txt)" % f.name)
        except Exception as e:  # noqa: BLE001
            cat["errors"].append("%s: %s" % (f.name, short(e)))


def pdf_pages(src, out, n, max_pages=3):
    """First pages of a PDF as PNG. Returns [(path, page number, text, method)]."""
    made = []
    pdftoppm = shutil.which("pdftoppm")
    with tempfile.TemporaryDirectory(prefix="talk-to-short-pdf-") as tmp:
        tmp = Path(tmp)
        if pdftoppm:
            ok, _, _ = run([pdftoppm, "-png", "-f", "1", "-l", str(max_pages), "-scale-to", str(LONG_SIDE),
                            str(src), str(tmp / "pg")], timeout=120)
            pages = sorted(tmp.glob("pg*.png"))
            if ok and pages:
                pdftotext = shutil.which("pdftotext")
                for i, pg in enumerate(pages, 1):
                    dst = out / "shots" / ("f%02d.png" % (n + i))
                    shutil.move(str(pg), dst)
                    text = ""
                    if pdftotext:
                        ok2, so, _ = run([pdftotext, "-f", str(i), "-l", str(i), str(src), "-"], timeout=40)
                        if ok2:
                            text = re.sub(r"\s+", " ", so).strip()[:500]
                    made.append((dst, i, text, "pdftoppm"))
                return made
        if platform.system() == "Darwin":
            dst = out / "shots" / ("f%02d.png" % (n + 1))
            if shutil.which("qlmanage"):
                ok, _, _ = run(["qlmanage", "-t", "-s", str(LONG_SIDE), "-o", str(tmp), str(src)], timeout=60)
                thumb = tmp / (src.name + ".png")
                if thumb.exists() and thumb.stat().st_size > 0:
                    shutil.move(str(thumb), dst)
                    return [(dst, 1, "", "Quick Look")]
            if shutil.which("sips"):
                ok, _, _ = run(["sips", "-s", "format", "png", str(src), "--out", str(dst)], timeout=60)
                if ok and dst.exists() and dst.stat().st_size > 0:
                    return [(dst, 1, "", "sips")]
    return made


# ---------------------------------------------------------------------------
# outputs
# ---------------------------------------------------------------------------
SHEET_CSS = """
*{box-sizing:border-box}html,body{margin:0;background:#17181b;color:#f2f2f2;font:15px/1.25 -apple-system,'Segoe UI',Roboto,Helvetica,Arial,sans-serif}
.grid{display:grid;grid-template-columns:repeat(%d,1fr);gap:14px;padding:14px;width:%dpx;align-items:start}
.cell{background:#24262b;border-radius:8px;overflow:hidden;border:1px solid #34373d}
.lab{padding:7px 9px 6px;display:flex;gap:8px;align-items:baseline;flex-wrap:wrap}
.id{font:700 22px/1 ui-monospace,Menlo,Consolas,monospace;color:#ffd84d}
.meta{color:#aeb3bd;font-size:13px}.hd{padding:0 9px 7px;color:#e6e6e6;font-size:13px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.pic{background:#3b3e45;text-align:center;font-size:0}
.pic img{max-width:100%%;max-height:860px;display:inline-block}
""" % (SHEET_COLS, SHEET_W)


def make_sheets(sess, out, cat):
    shots = [s for s in cat["shots"] if (out / s["file"]).exists()]
    if not shots:
        return 0
    b = sess.get()
    made = 0
    try:
        b.set_viewport(SHEET_W, 1000, 1, False)
        for k in range(0, len(shots), SHEET_N):
            group = shots[k:k + SHEET_N]
            cells = []
            for s in group:
                meta = "%s &middot; %dx%d" % (escape(s["kind"]), s["w"], s["h"])
                if s.get("dur"):
                    meta += " &middot; " + fmt_dur(s["dur"])
                cells.append('<div class="cell"><div class="lab"><span class="id">%s</span><span class="meta">%s</span></div>'
                             '<div class="hd">%s</div><div class="pic"><img src="%s"></div></div>' % (
                                 escape(s["id"]), meta, escape(s.get("heading") or s.get("alt") or (("(under: %s)" % s["context"]) if s.get("context") else "") or (s.get("text") or "")[:70] or s.get("url_label") or "") or "&nbsp;",
                                 escape(s["file"])))
            html = "<!doctype html><meta charset='utf-8'><style>%s</style><div class='grid'>%s</div>" % (SHEET_CSS, "".join(cells))
            page = out / "_sheet.html"
            page.write_text(html, encoding="utf-8")
            try:
                navigate(b, page.resolve().as_uri(), load_timeout=30, settle=0.2)
                h = b.eval("""(async () => {
                    await Promise.race([Promise.all([...document.images].map(i => i.decode().catch(() => 0))),
                                        new Promise(r => setTimeout(r, 20000))]);
                    await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
                    return Math.ceil(document.querySelector('.grid').getBoundingClientRect().bottom); })()""", timeout=40)
                h = int(max(200, min(h or 1000, 9000)))
                made += 1
                b.screenshot(out / ("sheet_%02d.png" % made), clip=(0, 0, SHEET_W, h))
            except (ConnectionError, OSError):
                raise
            except Exception as e:  # noqa: BLE001
                cat["errors"].append("contact sheet %d: %s" % (k // SHEET_N + 1, short(e)))
        try:
            (out / "_sheet.html").unlink()
        except OSError:
            pass
    finally:
        try:
            b.set_viewport(VIEW_W, VIEW_H, DSF, True)
        except Exception:  # noqa: BLE001
            pass
    return made


def logo_source_line(cat):
    """Where the logo came from, and a warning when it is not the one the page shows in its header."""
    logo = cat.get("logo") or {}
    src = logo.get("source", "")
    if src.startswith("header"):
        return src[:160] + "  (the logo the page shows in its header)"
    return "%s  (NOT taken from the page header: %s. It may be an old or different logo: LOOK at logo.png, and set brand.logo in plan.json when it is wrong)" % (
        src[:160], cat.get("logo_note") or "the header had none")


def write_catalog(out, cat):
    (out / "catalog.json").write_text(json.dumps(cat, indent=1, ensure_ascii=False), encoding="utf-8")
    site, brand = cat["site"], cat["brand"]
    lines = ["# Shots: %s" % (site.get("name") or site.get("host") or "files"), ""]
    if site.get("url"):
        lines.append("site: %s (%s)" % (site.get("name", ""), site.get("url", "")))
        if site.get("description"):
            lines.append("about: %s" % site["description"][:240])
        lines.append("accent %s (ink %s), background %s, text %s" % (
            brand.get("accent"), brand.get("accent_ink"), brand.get("site_bg"), brand.get("site_ink")))
        logo = cat.get("logo")
        lines.append("logo: %s" % ("%s %dx%d on chip %s" % (logo["file"], logo["w"], logo["h"], logo["chip_bg"]) if logo else "none found"))
        if logo:
            lines.append("logo source: %s" % logo_source_line(cat))
    lines += ["", "id | kind | size | heading | text", "--- | --- | --- | --- | ---"]
    for s in cat["shots"]:
        text = s.get("text") or s.get("alt") or ""
        if s["kind"] == "image" and s.get("alt"):
            text = "alt: " + s["alt"]
        if s.get("dur"):
            text = ("%s video. " % fmt_dur(s["dur"])) + text
        clean = lambda v: re.sub(r"\s+", " ", (v or "").replace("|", "/")).strip()  # noqa: E731
        head = clean(s.get("heading"))[:80] or (("(under: %s)" % clean(s["context"])[:66]) if s.get("context") else "")
        if s.get("embed"):
            text = "[PLAYER: check it on the sheet] " + text
        lines.append("%s | %s | %dx%d | %s | %s" % (s["id"], s["kind"], s["w"], s["h"], head, clean(text)[:150]))
    if cat.get("other_pages"):
        lines += ["", "## Other pages on this site (not captured)",
                  "A page here that matches what is said? Run gather.py again with it as one more --url."]
        lines += ["- %s  %s" % (p["url"], ("(%s)" % p["text"]) if p.get("text") else "") for p in cat["other_pages"]]
    if cat["errors"]:
        lines += ["", "## Errors"] + ["- " + e for e in cat["errors"]]
    if cat["skipped"]:
        lines += ["", "## Skipped"] + ["- " + e for e in cat["skipped"]]
    (out / "catalog.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def clear_old(out):
    """Remove what an earlier run left in this folder, and nothing else."""
    shots = out / "shots"
    if shots.is_dir():
        for f in shots.iterdir():
            if f.is_file() and re.match(r"^(p\d+(t|s\d+|i\d+)|f\d+)\.(png|jpg)$", f.name):
                f.unlink()
    for f in out.iterdir():
        if f.is_file() and (re.match(r"^sheet_\d+\.png$", f.name) or f.name in ("logo.png", "catalog.json", "catalog.md", "_sheet.html", "_text.html")):
            f.unlink()


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass
    ap = argparse.ArgumentParser(description="Capture a website and/or a folder of files as a catalog of shots.")
    ap.add_argument("--out", required=True, help="folder to write the catalog into")
    ap.add_argument("--url", action="append", nargs="+", default=[], help="page to capture (repeatable)")
    ap.add_argument("--files", action="append", nargs="+", default=[], help="files or folders to add")
    ap.add_argument("--excerpt", action="append", nargs="+", default=[], metavar="FILE:LINES",
                    help="exact lines of a text file as one screen, e.g. notes.md:12-18 (repeatable)")
    ap.add_argument("--max-pages", type=int, default=4, help="pages in total, crawled ones included (default 4)")
    ap.add_argument("--no-crawl", action="store_true", help="capture only the pages given with --url")
    args = ap.parse_args(argv)
    args.url = [u for group in args.url for u in group if u.strip()]
    args.files = [f for group in args.files for f in group]
    args.excerpt = [e for group in args.excerpt for e in group]
    if not args.url and not args.files and not args.excerpt:
        ap.error("give --url and/or --files")
    args.max_pages = max(1, min(args.max_pages, 25))

    out = Path(args.out).expanduser().resolve()
    (out / "shots").mkdir(parents=True, exist_ok=True)
    clear_old(out)
    cat = {
        "site": {"name": "", "host": "", "url": "", "title": "", "description": ""},
        "brand": {"accent": "#111111", "accent_ink": "#FFFFFF", "site_bg": "#FFFFFF", "site_ink": "#111111", "palette": ["#111111", "#FFFFFF"]},
        "logo": None, "shots": [], "errors": [], "skipped": [], "pages": []}

    def stop(*_):
        raise KeyboardInterrupt
    try:
        signal.signal(signal.SIGTERM, stop)
    except Exception:  # noqa: BLE001
        pass

    t0 = time.time()
    sess = Session()
    sheets = 0
    try:
        if args.url:
            try:
                gather_site(sess, args, out, cat)
            except BrowserNotFound as e:
                cat["errors"].append(str(e))
            except KeyboardInterrupt:
                cat["errors"].append("stopped before the site was finished")
                raise
            except Exception as e:  # noqa: BLE001
                cat["errors"].append("site: %s" % short(e))
                sess.recover()
        if args.files or args.excerpt:
            gather_files(args.files, out, cat, sess, args.excerpt)
        try:
            sheets = make_sheets(sess, out, cat)
        except BrowserNotFound as e:
            cat["errors"].append("no contact sheets: %s" % short(e))
        except Exception as e:  # noqa: BLE001
            cat["errors"].append("contact sheets: %s" % short(e))
    except KeyboardInterrupt:
        log("stopped")
    finally:
        sess.close()
        write_catalog(out, cat)

    kinds = {}
    for s in cat["shots"]:
        kinds[s["kind"]] = kinds.get(s["kind"], 0) + 1
    good = [p for p in cat["pages"] if not p.get("error")]
    log("")
    log("done in %.0f s  ->  %s" % (time.time() - t0, out))
    if cat["pages"]:
        log("pages   %d captured, %d failed" % (len(good), len(cat["pages"]) - len(good)))
    log("shots   %d  (%s)" % (len(cat["shots"]), ", ".join("%s %d" % kv for kv in sorted(kinds.items())) or "none"))
    if args.url:
        logo = cat["logo"]
        log("logo    %s" % ("yes, %dx%d, chip %s" % (logo["w"], logo["h"], logo["chip_bg"]) if logo else "no"))
        if logo:
            log("  from  %s" % logo_source_line(cat))
        log("accent  %s  (text on it %s; page %s, text %s)" % (
            cat["brand"]["accent"], cat["brand"]["accent_ink"], cat["brand"]["site_bg"], cat["brand"]["site_ink"]))
    try:                                       # time and memory, next to the other steps, when --out is <work>/material
        import resource
        work = out.parent
        if (work / "project.json").exists() or (work / "log").is_dir() or (work / "transcript").is_dir():
            div = 1048576 if sys.platform == "darwin" else 1024
            mb = lambda who: round(resource.getrusage(who).ru_maxrss / div, 1)  # noqa: E731
            (work / "log").mkdir(exist_ok=True)
            with (work / "log" / "steps.jsonl").open("a", encoding="utf-8") as f:
                f.write(json.dumps({"step": "gather", "seconds": round(time.time() - t0, 1),
                                    "peak_child_mb": mb(resource.RUSAGE_CHILDREN), "peak_self_mb": mb(resource.RUSAGE_SELF),
                                    "pages": len(cat["pages"]), "shots": len(cat["shots"]),
                                    "at": time.strftime("%Y-%m-%d %H:%M:%S")}) + "\n")
    except Exception:  # noqa: BLE001
        pass
    log("sheets  %d" % sheets)
    log("errors  %d%s" % (len(cat["errors"]), "".join("\n   - " + e for e in cat["errors"][:12])))
    if cat["skipped"]:
        log("skipped %d%s" % (len(cat["skipped"]), "".join("\n   - " + e for e in cat["skipped"][:8])))
    return 0 if cat["shots"] else 1


if __name__ == "__main__":
    sys.exit(main())
