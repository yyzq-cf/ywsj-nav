/* ywsj-nav · front-end interactions */
(function () {
  "use strict";

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
  const store = {
    get(key, fallback) {
      try { const v = localStorage.getItem(key); return v === null ? fallback : JSON.parse(v); }
      catch (e) { return fallback; }
    },
    set(key, val) { try { localStorage.setItem(key, JSON.stringify(val)); } catch (e) {} }
  };
  const qs = (key) => new URLSearchParams(location.search).get(key);

  function toast(message, type = "ok") {
    const wrap = $("#toasts");
    if (!wrap) return;
    const el = document.createElement("div");
    el.className = "toast " + type;
    el.innerHTML = '<svg class="ic"><use href="/static/icons.svg#' +
      (type === "err" ? "i-warn" : "i-check") + '"/></svg><span></span>';
    el.querySelector("span").textContent = message;
    wrap.appendChild(el);
    setTimeout(() => { el.classList.add("out"); setTimeout(() => el.remove(), 240); }, 2600);
  }
  window.navToast = toast;

  /* ---------------- theme ---------------- */
  function applyTheme(theme) {
    document.documentElement.dataset.theme = theme;
    store.set("nav-theme", theme);
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute("content", theme === "dark" ? "#070b16" : "#6366f1");
  }
  $$("[data-theme-toggle]").forEach((btn) => btn.addEventListener("click", () => {
    const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    applyTheme(next);
    toast(next === "dark" ? "已切换到暗色模式" : "已切换到亮色模式");
  }));

  /* ---------------- clock ---------------- */
  const weekNames = ["周日", "周一", "周二", "周三", "周四", "周五", "周六"];
  function tickClock() {
    const now = new Date();
    const pad = (n) => String(n).padStart(2, "0");
    const hmEl = $("#clock-hm");
    if (hmEl) hmEl.textContent = pad(now.getHours()) + ":" + pad(now.getMinutes());
    const secEl = $("#clock-sec");
    if (secEl) secEl.textContent = ":" + pad(now.getSeconds());
    const dateEl = $("#clock-date");
    if (dateEl) dateEl.textContent = `${now.getMonth() + 1} 月 ${now.getDate()} 日`;
    const weekEl = $("#clock-week");
    if (weekEl) weekEl.textContent = weekNames[now.getDay()];
    const lunarEl = $("#clock-lunar");
    if (lunarEl) {
      try {
        let lunar = new Intl.DateTimeFormat("zh-CN-u-ca-chinese", {
          month: "long", day: "numeric"
        }).format(now);
        const cnDay = ["", "初一", "初二", "初三", "初四", "初五", "初六", "初七", "初八", "初九", "初十",
          "十一", "十二", "十三", "十四", "十五", "十六", "十七", "十八", "十九", "二十",
          "廿一", "廿二", "廿三", "廿四", "廿五", "廿六", "廿七", "廿八", "廿九", "三十"];
        lunar = lunar.replace(/(\d+)日/, (m, d) => cnDay[Number(d)] || m);
        lunarEl.textContent = "农历" + lunar;
      } catch (e) { lunarEl.textContent = ""; }
    }
    setTimeout(tickClock, 1000 - (Date.now() % 1000));
  }
  tickClock();

  /* ---------------- 图标懒加载（进入视口才请求 favicon） ---------------- */
  (function lazyIcons() {
    const imgs = $$("img[data-src]");
    if (!imgs.length) return;
    const load = (img) => {
      if (!img.dataset.src) return;
      img.src = img.dataset.src;
      delete img.dataset.src;
    };
    if (!("IntersectionObserver" in window)) { imgs.forEach(load); return; }
    const io = new IntersectionObserver((entries) => {
      entries.forEach((e) => {
        if (e.isIntersecting) { load(e.target); io.unobserve(e.target); }
      });
    }, { rootMargin: "200px 0px" });
    imgs.forEach((img) => io.observe(img));
  })();

  /* ---------------- calculator ---------------- */
  (function initCalculator() {
    const card = $("#calc-card");
    if (!card) return;
    const screen = $("#calc-screen");
    const expr = $("#calc-expr");
    let cur = "0", prev = null, op = null, fresh = true;

    const fmt = (n) => {
      if (!isFinite(n)) return "错误";
      const r = Math.round(n * 1e10) / 1e10;
      let s = String(r);
      if (s.includes("e")) s = r.toFixed(8).replace(/\.?0+$/, "");
      return s;
    };
    const show = () => {
      screen.textContent = cur;
      expr.textContent = prev !== null && op ? prev + " " + { add: "+", sub: "−", mul: "×", div: "÷" }[op] : "\u00a0";
    };
    const apply = (a, b, o) => o === "add" ? a + b : o === "sub" ? a - b : o === "mul" ? a * b : b === 0 ? NaN : a / b;

    function press(k) {
      if (/^[0-9]$/.test(k)) {
        cur = fresh || cur === "0" ? k : cur + k;
        fresh = false;
      } else if (k === "dot") {
        if (fresh) { cur = "0."; fresh = false; }
        else if (!cur.includes(".")) cur += ".";
      } else if (k === "clear") {
        cur = "0"; prev = null; op = null; fresh = true;
      } else if (k === "back") {
        if (!fresh) cur = cur.length > 1 ? cur.slice(0, -1) : "0";
      } else if (k === "neg") {
        cur = cur.startsWith("-") ? cur.slice(1) : (cur === "0" ? cur : "-" + cur);
      } else if (k === "pct") {
        cur = fmt(parseFloat(cur) / 100);
        fresh = false;
      } else if (["add", "sub", "mul", "div"].includes(k)) {
        const val = parseFloat(cur);
        if (prev !== null && op && !fresh) { prev = apply(parseFloat(prev), val, op); cur = fmt(prev); }
        else prev = val;
        op = k; fresh = true;
      } else if (k === "eq") {
        if (prev !== null && op) {
          const val = parseFloat(cur);
          const res = apply(parseFloat(prev), val, op);
          expr.textContent = prev + " " + { add: "+", sub: "−", mul: "×", div: "÷" }[op] + " " + cur + " =";
          cur = fmt(res); prev = null; op = null; fresh = true;
          screen.textContent = cur;
          return;
        }
      }
      show();
    }
    $("#calc-pad").addEventListener("click", (e) => {
      const btn = e.target.closest(".ck");
      if (btn) press(btn.dataset.k);
    });
    card.addEventListener("keydown", (e) => {
      const map = { "+": "add", "-": "sub", "*": "mul", "/": "div", "Enter": "eq", "=": "eq", "Escape": "clear", "Backspace": "back", "%": "pct", ".": "dot" };
      if (/^[0-9]$/.test(e.key)) { press(e.key); e.preventDefault(); }
      else if (map[e.key]) { press(map[e.key]); e.preventDefault(); }
    });
    card.tabIndex = 0;
    show();
  })();

  /* ---------------- calendar ---------------- */
  (function initCalendar() {
    const card = $("#cal-card");
    if (!card) return;
    const grid = $("#cal-grid"), title = $("#cal-title"), lunarNote = $("#cal-lunar");
    const cnDay = ["", "初一", "初二", "初三", "初四", "初五", "初六", "初七", "初八", "初九", "初十",
      "十一", "十二", "十三", "十四", "十五", "十六", "十七", "十八", "十九", "二十",
      "廿一", "廿二", "廿三", "廿四", "廿五", "廿六", "廿七", "廿八", "廿九", "三十"];
    let view = new Date(), selected = new Date();
    let lunarFmt;
    try { lunarFmt = new Intl.DateTimeFormat("zh-CN-u-ca-chinese", { month: "long", day: "numeric" }); }
    catch (e) { lunarFmt = null; }
    /* 节假日数据：{ "2026-01-01": {n:"元旦", o:1(休)/0(班)} } */
    const HOL = {};
    try {
      const src = window.NAV_HOLIDAYS || {};
      Object.keys(src).forEach((y) => (src[y] || []).forEach((it) => { HOL[y + "-" + it.d] = { n: it.n, o: it.o }; }));
    } catch (e) { /* 忽略 */ }
    const pad2 = (n) => (n < 10 ? "0" + n : "" + n);
    const keyOf = (d) => d.getFullYear() + "-" + pad2(d.getMonth() + 1) + "-" + pad2(d.getDate());
    const holOf = (d) => HOL[keyOf(d)] || null;
    const lunarOf = (d) => {
      if (!lunarFmt) return "";
      try {
        const parts = lunarFmt.formatToParts(d);
        const m = parts.find((p) => p.type === "month"), dd = parts.find((p) => p.type === "day");
        const day = cnDay[Number(dd ? dd.value : 0)] || (dd ? dd.value + "日" : "");
        return "农历" + (m ? m.value : "") + day;
      } catch (e) { return ""; }
    };
    const sameDay = (a, b) => a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate();

    function render() {
      const y = view.getFullYear(), m = view.getMonth();
      if (yearSel && yearSel.value !== String(y)) yearSel.value = String(y);
      if (monthSel && monthSel.value !== String(m)) monthSel.value = String(m);
      grid.innerHTML = "";
      const first = new Date(y, m, 1);
      const start = new Date(y, m, 1 - first.getDay());
      const today = new Date();
      for (let i = 0; i < 42; i++) {
        const d = new Date(start.getFullYear(), start.getMonth(), start.getDate() + i);
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "cal-cell";
        const h = holOf(d);
        const num = document.createElement("span");
        num.className = "cal-num";
        num.textContent = String(d.getDate());
        btn.appendChild(num);
        if (h) {
          const tag = document.createElement("span");
          tag.className = "cal-tag";
          tag.textContent = h.o ? h.n : "班";
          btn.appendChild(tag);
          btn.classList.add(h.o ? "holiday" : "workday");
          btn.title = h.n + (h.o ? " · 放假" : " · 调休上班");
        }
        if (d.getMonth() !== m) btn.classList.add("dim");
        else if (!h && (d.getDay() === 0 || d.getDay() === 6)) btn.classList.add("weekend");
        if (sameDay(d, today)) btn.classList.add("today");
        if (sameDay(d, selected)) btn.classList.add("sel");
        btn.addEventListener("click", () => { selected = d; render(); });
        grid.appendChild(btn);
      }
      lunarNote.textContent = lunarOf(selected) + (holOf(selected) ? " · " + holOf(selected).n : "");
    }
    /* 年份/月份下拉 */
    const yearSel = $("#cal-year"), monthSel = $("#cal-month");
    if (yearSel) {
      const nowY = new Date().getFullYear();
      const html = [];
      for (let yy = nowY - 50; yy <= nowY + 30; yy++) html.push(`<option value="${yy}">${yy} 年</option>`);
      yearSel.innerHTML = html.join("");
      yearSel.addEventListener("change", () => {
        view = new Date(Number(yearSel.value), view.getMonth(), 1);
        selected = new Date(Number(yearSel.value), view.getMonth(), Math.min(selected.getDate(), 28));
        render();
      });
    }
    if (monthSel) {
      const html = [];
      for (let mm = 0; mm < 12; mm++) html.push(`<option value="${mm}">${mm + 1} 月</option>`);
      monthSel.innerHTML = html.join("");
      monthSel.addEventListener("change", () => {
        const day = Math.min(selected.getDate(), 28);
        view = new Date(view.getFullYear(), Number(monthSel.value), 1);
        selected = new Date(view.getFullYear(), Number(monthSel.value), day);
        render();
      });
    }
    $("#cal-prev").addEventListener("click", () => { view = new Date(view.getFullYear(), view.getMonth() - 1, 1); render(); });
    $("#cal-next").addEventListener("click", () => { view = new Date(view.getFullYear(), view.getMonth() + 1, 1); render(); });
    $("#cal-today").addEventListener("click", () => { const t = new Date(); view = new Date(t.getFullYear(), t.getMonth(), 1); selected = t; render(); });
    render();
  })();

  /* ---------------- analog clock ---------------- */
  (function tickAnalog() {
    const root = $("#analog-clock");
    if (!root) return;
    const hh = root.querySelector(".ac-hour");
    const mm = root.querySelector(".ac-min");
    const ss = root.querySelector(".ac-sec");
    const setRot = (el, deg) => { if (el) el.style.transform = `rotate(${deg}deg)`; };
    function frame() {
      const now = new Date();
      const m = now.getMinutes(), h = now.getHours() % 12;
      const s = now.getSeconds() + now.getMilliseconds() / 1000;
      setRot(hh, (h + m / 60) * 30);
      setRot(mm, (m + s / 60) * 6);
      setRot(ss, s * 6);
      requestAnimationFrame(frame);
    }
    frame();
  })();

  /* ---------------- stopwatch ---------------- */
  const swCard = $("#stopwatch-card");
  if (swCard) {
    const swMain = $("#sw-main"), swMs = $("#sw-ms");
    const swStart = $("#sw-start"), swLap = $("#sw-lap"), swReset = $("#sw-reset");
    const swStatus = $("#sw-status"), swLaps = $("#sw-laps");
    const showMs = swCard.dataset.showMs !== "0";
    if (!showMs && swMs) swMs.hidden = true;
    let swT0 = 0, swAccum = 0, swRaf = 0, swLapsData = [], swRunning = false;

    const fmt = (ms) => {
      const total = Math.max(0, Math.floor(ms));
      const cs = Math.floor(total / 10) % 100;
      const s = Math.floor(total / 1000) % 60;
      const m = Math.floor(total / 60000) % 60;
      const h = Math.floor(total / 3600000);
      const main = (h ? String(h).padStart(2, "0") + ":" : "") +
        String(m).padStart(2, "0") + ":" + String(s).padStart(2, "0");
      return { main, ms: "." + String(cs).padStart(2, "0") };
    };
    const paint = () => {
      const elapsed = swAccum + (swRunning ? performance.now() - swT0 : 0);
      const t = fmt(elapsed);
      swMain.textContent = t.main;
      if (showMs) swMs.textContent = t.ms;
    };
    const loop = () => {
      if (!swRunning) return;
      paint();
      swRaf = requestAnimationFrame(loop);
    };
    const renderLaps = () => {
      if (!swLapsData.length) { swLaps.hidden = true; swLaps.innerHTML = ""; return; }
      const deltas = swLapsData.map((v, i) => v - (i ? swLapsData[i - 1] : 0));
      const min = Math.min(...deltas), max = Math.max(...deltas);
      swLaps.hidden = false;
      swLaps.innerHTML = swLapsData.map((v, i) => {
        const cls = swLapsData.length > 2 && deltas[i] === min ? "sw-best"
          : (swLapsData.length > 2 && deltas[i] === max ? "sw-worst" : "");
        const a = fmt(deltas[i]), b = fmt(v);
        return `<li class="${cls}"><span>#${i + 1} · ${a.main}${showMs ? a.ms : ""}</span>` +
          `<span>${b.main}${showMs ? b.ms : ""}</span></li>`;
      }).join("");
    };
    const sync = () => {
      swCard.classList.toggle("sw-running", swRunning);
      swStart.textContent = swRunning ? "暂停" : (swAccum > 0 ? "继续" : "开始");
      swLap.disabled = !swRunning;
      swReset.disabled = swRunning || swAccum <= 0;
      swStatus.textContent = swRunning ? "计时中" : (swAccum > 0 ? "已暂停" : "就绪");
    };
    swStart.addEventListener("click", () => {
      if (swRunning) {
        swAccum += performance.now() - swT0;
        swRunning = false;
        cancelAnimationFrame(swRaf);
      } else {
        swT0 = performance.now();
        swRunning = true;
        swRaf = requestAnimationFrame(loop);
      }
      paint(); sync();
    });
    swLap.addEventListener("click", () => {
      if (!swRunning) return;
      swLapsData.push(swAccum + (performance.now() - swT0));
      renderLaps();
    });
    swReset.addEventListener("click", () => {
      if (swRunning) return;
      swAccum = 0; swLapsData = []; swRunning = false;
      cancelAnimationFrame(swRaf);
      paint(); renderLaps(); sync();
    });
    paint(); sync();
    // 键盘空格控制：焦点不在输入框内时
    document.addEventListener("keydown", (e) => {
      if (e.code !== "Space" || e.target.closest("input, textarea, select, [contenteditable]")) return;
      if (!swCard.offsetParent) return;
      e.preventDefault();
      swStart.click();
    });
  }

  /* ---------------- weather ---------------- */
  const WMO = {
    0: ["☀️", "晴"], 1: ["🌤️", "大部晴朗"], 2: ["⛅", "多云"], 3: ["☁️", "阴"],
    45: ["🌫️", "雾"], 48: ["🌫️", "雾凇"], 51: ["🌦️", "毛毛雨"], 53: ["🌦️", "小雨"],
    55: ["🌧️", "细雨"], 61: ["🌦️", "小雨"], 63: ["🌧️", "中雨"], 65: ["🌧️", "大雨"],
    66: ["🌧️", "冻雨"], 67: ["🌧️", "冻雨"], 71: ["🌨️", "小雪"], 73: ["❄️", "中雪"],
    75: ["❄️", "大雪"], 77: ["🌨️", "雪粒"], 80: ["🌦️", "阵雨"], 81: ["🌧️", "阵雨"],
    82: ["⛈️", "强阵雨"], 85: ["🌨️", "阵雪"], 86: ["❄️", "强阵雪"],
    95: ["⛈️", "雷阵雨"], 96: ["⛈️", "雷雨冰雹"], 99: ["⛈️", "强雷雨冰雹"]
  };
  function weatherInfo(code) { return WMO[code] || ["🌡️", "未知"]; }

  async function loadWeather() {
    const card = $("#weather-card");
    if (!card) return;
    const lat = card.dataset.lat, lon = card.dataset.lon;
    if (!lat || !lon) return;
    const cacheKey = "nav-weather-" + lat + "-" + lon;
    let data = null;
    try {
      const cached = JSON.parse(sessionStorage.getItem(cacheKey) || "null");
      if (cached && Date.now() - cached.at < 30 * 60 * 1000) data = cached.data;
    } catch (e) {}
    if (!data) {
      const url = "https://api.open-meteo.com/v1/forecast?latitude=" + lat +
        "&longitude=" + lon + "&current=temperature_2m,weather_code,wind_speed_10m" +
        "&daily=weather_code,temperature_2m_max,temperature_2m_min" +
        "&timezone=auto&forecast_days=3";
      const ctrl = new AbortController();
      const timer = setTimeout(() => ctrl.abort(), 8000);
      try {
        const resp = await fetch(url, { signal: ctrl.signal });
        data = await resp.json();
        sessionStorage.setItem(cacheKey, JSON.stringify({ at: Date.now(), data }));
      } catch (e) {
        card.style.opacity = ".6";
        $("#weather-desc").textContent = "天气获取失败";
        return;
      } finally { clearTimeout(timer); }
    }
    try {
      const cur = data.current, daily = data.daily;
      const [icon, text] = weatherInfo(cur.weather_code);
      const box = $("#weather-icon");
      if (box) box.textContent = icon;
      const temp = $("#weather-temp");
      if (temp) temp.textContent = Math.round(cur.temperature_2m);
      const desc = $("#weather-desc");
      if (desc) desc.textContent = text + " · 风速 " + Math.round(cur.wind_speed_10m) + "km/h";
      const range = $("#weather-range");
      if (range) range.textContent = "最高 " + Math.round(daily.temperature_2m_max[0]) +
        "° / 最低 " + Math.round(daily.temperature_2m_min[0]) + "°";
      const days = $("#weather-days");
      if (days) {
        days.innerHTML = "";
        const labels = ["今天", "明天", "后天"];
        for (let i = 0; i < 3; i++) {
          const [di, dt] = weatherInfo(daily.weather_code[i]);
          const el = document.createElement("div");
          el.className = "wday";
          el.innerHTML = '<span>' + (labels[i] || "") + '</span><b title="' + dt + '">' + di +
            '</b><i>' + Math.round(daily.temperature_2m_max[i]) + "° " +
            Math.round(daily.temperature_2m_min[i]) + "°</i>";
          days.appendChild(el);
        }
      }
    } catch (e) {}
  }
  loadWeather();

  /* ---------------- state ---------------- */
  const prefView = store.get("nav-view", window.NAV.defaultView || "grid");
  const prefSort = store.get("nav-sort", window.NAV.defaultSort || "default");
  let state = {
    filter: "all",
    cat: Number(window.PAGE && window.PAGE.cat) || 0,
    q: (window.PAGE && window.PAGE.q) || "",
    tag: (window.PAGE && window.PAGE.tag) || "",
    view: prefView,
    sort: prefSort
  };
  if (state.q) state.filter = "search";
  if (state.tag) state.filter = "tag";
  if (state.cat && !state.q && !state.tag) state.filter = "cat";

  const content = $("#content");
  const cards = $$(".link-card");
  cards.forEach((card) => {
    card.dataset.search = [card.dataset.title, card.dataset.desc, card.dataset.url,
      card.dataset.host, card.dataset.tags].join(" ").toLowerCase();
  });
  const favs = new Set();
  const recents = (store.get("nav-recent", []) || []).map(Number);
  const expandedCats = new Set(store.get("nav-expanded", []).map(String));

  function syncCollapse() {
    const forceOpen = state.filter !== "all" || !!state.q.trim();
    $$(".cat-block").forEach((block) => {
      const cid = String(block.dataset.blockCat);
      const total = $$(".link-card", block).length;
      const btn = $(".cat-toggle", block);
      if (!btn) { block.classList.remove("collapsed"); return; }
      const collapsed = !forceOpen && !expandedCats.has(cid);
      block.classList.toggle("collapsed", collapsed);
      btn.classList.toggle("open", !collapsed);
      const label = btn.querySelector("span");
      if (label) label.textContent = collapsed ? "展开全部 " + total + " 个站点" : "收起";
    });
  }
  $$("[data-cat-toggle]").forEach((btn) => btn.addEventListener("click", () => {
    const cid = String(btn.dataset.catToggle);
    if (expandedCats.has(cid)) expandedCats.delete(cid); else expandedCats.add(cid);
    store.set("nav-expanded", Array.from(expandedCats));
    syncCollapse();
    if (expandedCats.has(cid)) {
      const block = btn.closest(".cat-block");
      if (block && block.classList.contains("collapsed") === false && window.scrollY > 800) {
        // keep scroll position; no jump
      }
    }
  }));

  $$("[data-cat-caret]").forEach((btn) => btn.addEventListener("click", () => {
    const node = btn.closest(".side-cat-node");
    if (!node) return;
    const collapsed = node.classList.toggle("collapsed");
    btn.setAttribute("aria-expanded", String(!collapsed));
  }));

  function applyView(view) {
    state.view = view;
    store.set("nav-view", view);
    if (!content) return;
    content.classList.remove("view-list", "view-compact");
    if (view === "list") content.classList.add("view-list");
    if (view === "compact") content.classList.add("view-compact");
    $$(".view-btn").forEach((b) => b.classList.toggle("active", b.dataset.view === view));
  }

  function sortCards() {
    $$(".link-grid").forEach((grid) => {
      const items = $$(".link-card", grid);
      items.sort((a, b) => {
        if (state.sort === "hot") return Number(b.dataset.clicks) - Number(a.dataset.clicks);
        if (state.sort === "new") return Number(b.dataset.id) - Number(a.dataset.id);
        if (state.sort === "name") return a.dataset.title.localeCompare(b.dataset.title, "zh-CN");
        return 0;
      });
      items.forEach((el) => grid.appendChild(el));
    });
  }

  function markFavs() {
    $$(".fav-btn").forEach((btn) => {
      btn.classList.toggle("is-fav", favs.has(Number(btn.dataset.fav)));
    });
    const el = $("#fav-count");
    if (el) el.textContent = favs.size;
  }

  function matches(card, q) {
    if (!q) return true;
    return card.dataset.search.indexOf(q.toLowerCase()) !== -1;
  }

  function applyFilters() {
    if (!content) return;
    const q = state.q.trim();
    const recentSet = new Set(recents);
    let catSubtree = null;
    if (state.filter === "cat") {
      const btn = $('.side-cat[data-cat="' + state.cat + '"]');
      const raw = btn ? btn.dataset.subtree : "";
      catSubtree = raw ? new Set(raw.split(",").map(Number)) : new Set([Number(state.cat)]);
    }
    let visible = 0;
    $$(".cat-block").forEach((block) => {
      let blockVisible = 0;
      $$(".link-card", block).forEach((card) => {
        let ok = true;
        if (state.filter === "cat") ok = catSubtree.has(Number(card.dataset.cat));
        else if (state.filter === "fav") ok = favs.has(Number(card.dataset.id));
        else if (state.filter === "recent") ok = recentSet.has(Number(card.dataset.id));
        else if (state.filter === "tag") ok = (card.dataset.tags || "").split(",").includes(state.tag);
        if (ok && q) ok = matches(card, q);
        card.classList.toggle("is-hidden", !ok);
        if (ok) { visible++; blockVisible++; }
      });
      block.classList.toggle("is-hidden", blockVisible === 0);
    });
    const empty = $("#empty-state");
    if (empty) empty.hidden = visible > 0;

    const title = $("#current-title");
    if (title) {
      if (state.filter === "fav") title.textContent = "我的收藏";
      else if (state.filter === "recent") title.textContent = "最近访问";
      else if (state.filter === "cat") {
        const active = $('.side-cat[data-cat="' + state.cat + '"] .cat-name');
        title.textContent = active ? active.textContent : "分类";
      } else if (state.filter === "tag") title.textContent = "#" + state.tag;
      else if (q) title.textContent = '搜索 "' + q + '"';
      else title.textContent = "全部站点";
    }
    const count = $("#current-count");
    if (count) count.textContent = visible + " 个站点";
    const clear = $("#clear-filter");
    if (clear) clear.hidden = state.filter === "all" && !q;

    $$(".side-link, .cat-chip").forEach((el) => el.classList.remove("active"));
    if (state.filter === "all" && !q) {
      const all = $('.side-link[data-filter="all"]');
      if (all) all.classList.add("active");
      const chip = $('.cat-chip[data-filter="all"]');
      if (chip) chip.classList.add("active");
    } else if (state.filter === "cat") {
      $$('.side-link[data-cat="' + state.cat + '"], .cat-chip[data-cat="' + state.cat + '"]').forEach((el) => el.classList.add("active"));
      const activeSide = $('.side-cat[data-cat="' + state.cat + '"]');
      let node = activeSide ? activeSide.closest(".side-cat-node") : null;
      while (node) {
        node.classList.remove("collapsed");
        node = node.parentElement ? node.parentElement.closest(".side-cat-node") : null;
      }
    } else {
      $$('.side-link[data-filter="' + state.filter + '"], .cat-chip[data-filter="' + state.filter + '"]').forEach((el) => el.classList.add("active"));
    }
    syncCollapse();
  }

  function setFilter(filter, cat) {
    state.filter = filter;
    state.cat = filter === "cat" ? Number(cat) : 0;
    state.q = "";
    state.tag = "";
    const input = $("#search-input");
    if (input) input.value = "";
    const cleanUrl = filter === "cat" ? "/c/" + state.cat : "/";
    try { history.replaceState({}, "", cleanUrl); } catch (e) {}
    applyFilters();
    if (filter === "cat") {
      let block = $('.cat-block[data-block-cat="' + state.cat + '"]');
      if (!block || block.classList.contains("is-hidden")) block = $(".cat-block:not(.is-hidden)");
      if (block) block.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  }

  /* ---------------- view / sort ---------------- */
  applyView(state.view);
  $$(".view-btn").forEach((btn) => btn.addEventListener("click", () => {
    applyView(btn.dataset.view);
    store.set("nav-view", state.view);
  }));
  sortCards();
  const sortLabel = { default: "默认排序", hot: "最热门", new: "最新添加", name: "名称 A-Z" };
  const sortLabelEl = $("#sort-label");
  if (sortLabelEl) sortLabelEl.textContent = sortLabel[state.sort] || "默认排序";
  $$("#sort-menu button").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.sort === state.sort);
    btn.addEventListener("click", () => {
      state.sort = btn.dataset.sort;
      store.set("nav-sort", state.sort);
      if (sortLabelEl) sortLabelEl.textContent = sortLabel[state.sort] || "默认排序";
      $$("#sort-menu button").forEach((b) => b.classList.toggle("active", b === btn));
      $("#sort-menu").hidden = true;
      sortCards();
    });
  });
  const sortToggle = $("#sort-toggle");
  if (sortToggle) sortToggle.addEventListener("click", (e) => {
    e.stopPropagation();
    $("#sort-menu").hidden = !$("#sort-menu").hidden;
  });

  /* ---------------- favorites / recents ---------------- */
  markFavs();
  function loadFavorites() {
    if (!window.NAV.loggedIn) { markFavs(); return; }
    fetch("/api/public/favorites", { headers: { "Accept": "application/json" } })
      .then((r) => r.json())
      .then((d) => {
        favs.clear();
        (d.items || []).forEach((id) => favs.add(Number(id)));
        markFavs();
        if (state.filter === "fav") applyFilters();
      })
      .catch(() => {});
  }
  loadFavorites();

  async function toggleFav(id) {
    if (!window.NAV.loggedIn) {
      toast("登录后即可收藏站点并同步到账号", "err");
      setTimeout(() => { window.location.href = "/login?next=" + encodeURIComponent(location.pathname + location.search); }, 900);
      return;
    }
    const on = favs.has(id);
    try {
      const resp = await fetch("/api/public/favorites/" + id, {
        method: on ? "DELETE" : "POST",
        headers: { "X-CSRF-Token": window.NAV.csrf, "Accept": "application/json" }
      });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) throw new Error(data.msg || "操作失败");
      favs.clear();
      (data.items || []).forEach((v) => favs.add(Number(v)));
      toast(data.msg || (on ? "已取消收藏" : "已收藏"));
    } catch (err) {
      toast(err.message || "操作失败", "err");
      return;
    }
    markFavs();
    if (state.filter === "fav") applyFilters();
  }
  $$(".fav-btn").forEach((btn) => btn.addEventListener("click", (e) => {
    e.preventDefault();
    e.stopPropagation();
    toggleFav(Number(btn.dataset.fav));
  }));
  $$(".card-main").forEach((a) => a.addEventListener("click", () => {
    const card = a.closest(".link-card");
    const id = Number(card.dataset.id);
    const idx = recents.indexOf(id);
    if (idx >= 0) recents.splice(idx, 1);
    recents.unshift(id);
    if (recents.length > 24) recents.length = 24;
    store.set("nav-recent", recents);
  }));

  $$(".side-link[data-filter], .cat-chip[data-filter]").forEach((btn) => {
    btn.addEventListener("click", () => {
      if (btn.dataset.filter === "cat") setFilter("cat", btn.dataset.cat);
      else setFilter(btn.dataset.filter);
    });
  });
  const clearFilter = $("#clear-filter");
  if (clearFilter) clearFilter.addEventListener("click", () => setFilter("all"));
  const emptyReset = $("#empty-reset");
  if (emptyReset) emptyReset.addEventListener("click", () => setFilter("all"));

  const scrollCats = $("[data-scroll-cats]");
  if (scrollCats) scrollCats.addEventListener("click", () => {
    const target = $("#cat-scroller") || $("#categories");
    if (target) target.scrollIntoView({ behavior: "smooth", block: "start" });
  });

  /* ---------------- search + engines ---------------- */
  const engines = (window.NAV.engines || []);
  let activeEngine = engines[0] || { name: "百度", url: "https://www.baidu.com/s?wd=" };
  try {
    const saved = localStorage.getItem("nav-engine");
    if (saved) {
      const found = engines.find((e) => e.name === saved);
      if (found) activeEngine = found;
    }
  } catch (e) {}
  const engineName = $("#engine-name");
  const engineLogo = $("#engine-logo");
  const engineDot = $("#engine-dot");
  function paintEngineIcon(icon) {
    if (!engineLogo || !engineDot) return;
    if (icon) {
      engineLogo.src = icon;
      engineLogo.hidden = false;
      engineDot.hidden = true;
    } else {
      engineLogo.hidden = true;
      engineLogo.removeAttribute("src");
      engineDot.hidden = false;
    }
  }
  if (engineName) engineName.textContent = activeEngine.name;
  paintEngineIcon(activeEngine.icon);
  const engineToggle = $("[data-engine-toggle]");
  if (engineToggle) engineToggle.addEventListener("click", (e) => {
    e.stopPropagation();
    const menu = $("#engine-menu");
    menu.hidden = !menu.hidden;
  });
  $$(".engine-opt").forEach((opt) => {
    opt.classList.toggle("active", opt.dataset.name === activeEngine.name);
    opt.addEventListener("click", () => {
      activeEngine = { name: opt.dataset.name, url: opt.dataset.engine, icon: opt.dataset.icon || "" };
      if (engineName) engineName.textContent = activeEngine.name;
      paintEngineIcon(activeEngine.icon);
      try { localStorage.setItem("nav-engine", activeEngine.name); } catch (e) {}
      $$(".engine-opt").forEach((o) => o.classList.toggle("active", o === opt));
      $("#engine-menu").hidden = true;
      toast("搜索引擎：" + activeEngine.name);
      $("#search-input").focus();
    });
  });

  function webSearch(q) {
    if (!q) return;
    const url = activeEngine.url + encodeURIComponent(q);
    window.open(url, "_blank", "noopener");
  }

  const searchInput = $("#search-input");
  const searchResults = $("#search-results");
  let srItems = [], srActive = -1, srTimer = null;

  function hideResults() {
    if (searchResults) searchResults.hidden = true;
    srItems = []; srActive = -1;
  }

  function showResults(q) {
    if (!searchResults || !searchInput) return;
    if (!q) { hideResults(); return; }
    const needle = q.toLowerCase();
    const hits = cards.filter((c) => c.dataset.search.indexOf(needle) !== -1).slice(0, 7);
    const cats = $$(".side-cat").filter((c) =>
      c.querySelector(".cat-name").textContent.toLowerCase().indexOf(needle) !== -1).slice(0, 3);
    let html = "";
    if (cats.length) {
      html += '<div class="sr-group">分类</div>';
      cats.forEach((c) => {
        html += '<button type="button" class="sr-item" data-kind="cat" data-cat="' +
          c.dataset.cat + '"><span class="sr-icon">' +
          c.querySelector(".cat-ico").textContent + '</span><span class="sr-body">' +
          '<span class="sr-name">' + esc(c.querySelector(".cat-name").textContent) +
          '</span><span class="sr-meta">' + c.querySelector("em").textContent +
          ' 个站点</span></span><span class="sr-go">筛选</span></button>';
      });
    }
    if (hits.length) {
      html += '<div class="sr-group">站内站点</div>';
      hits.forEach((c) => {
        const img = c.querySelector(".card-icon img");
        html += '<button type="button" class="sr-item" data-kind="link" data-href="' +
          c.querySelector(".card-main").getAttribute("href") + '"><span class="sr-icon">' +
          (img ? '<img src="' + img.getAttribute("src") + '" alt="">' : esc(c.querySelector(".icon-letter").textContent)) +
          '</span><span class="sr-body"><span class="sr-name">' + esc(c.dataset.title) +
          '</span><span class="sr-meta">' + esc(c.dataset.host) +
          (c.dataset.desc ? " · " + esc(c.dataset.desc) : "") +
          '</span></span><span class="sr-go">↵</span></button>';
      });
    }
    html += '<div class="sr-group">全网搜索</div>' +
      '<button type="button" class="sr-item" data-kind="web"><span class="sr-icon">' +
      '<svg class="ic"><use href="/static/icons.svg#i-search"/></svg></span>' +
      '<span class="sr-body"><span class="sr-name">用 ' + esc(activeEngine.name) + ' 搜索 “' +
      esc(q) + '”</span><span class="sr-meta">在新标签页打开</span></span>' +
      '<span class="sr-go">↵</span></button>';
    searchResults.innerHTML = html;
    searchResults.hidden = false;
    srItems = $$(".sr-item", searchResults);
    srActive = -1;
    srItems.forEach((item) => item.addEventListener("click", () => {
      if (item.dataset.kind === "link") window.open(item.dataset.href, "_blank", "noopener");
      else if (item.dataset.kind === "cat") setFilter("cat", item.dataset.cat);
      else webSearch(searchInput.value.trim());
      hideResults();
    }));
  }

  function esc(str) {
    return String(str == null ? "" : str).replace(/[&<>"']/g, (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  if (searchInput) {
    searchInput.addEventListener("input", () => {
      clearTimeout(srTimer);
      srTimer = setTimeout(() => {
        const q = searchInput.value.trim();
        showResults(q);
        if (q.length >= 1) {
          state.q = q; state.filter = "search"; state.tag = ""; state.cat = 0;
          applyFilters();
        } else {
          state.q = ""; state.filter = "all"; state.cat = 0;
          applyFilters();
        }
      }, 120);
    });
    searchInput.addEventListener("keydown", (e) => {
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        if (!srItems.length) return;
        e.preventDefault();
        const dir = e.key === "ArrowDown" ? 1 : -1;
        srActive = (srActive + dir + srItems.length) % srItems.length;
        srItems.forEach((it, i) => it.classList.toggle("active", i === srActive));
        srItems[srActive].scrollIntoView({ block: "nearest" });
      } else if (e.key === "Enter") {
        if (srActive >= 0 && srItems[srActive]) {
          e.preventDefault();
          srItems[srActive].click();
        }
      } else if (e.key === "Escape") {
        hideResults();
        searchInput.blur();
      }
    });
  }

  const searchForm = $("#search-form");
  if (searchForm) searchForm.addEventListener("submit", (e) => {
    e.preventDefault();
    const q = searchInput.value.trim();
    if (!q) { searchInput.focus(); return; }
    if (srActive >= 0 && srItems[srActive]) { srItems[srActive].click(); return; }
    webSearch(q);
  });

  $$("[data-quick]").forEach((btn) => btn.addEventListener("click", () => {
    if (!searchInput) return;
    searchInput.value = btn.dataset.quick;
    state.q = btn.dataset.quick;
    state.filter = "search";
    state.cat = 0;
    applyFilters();
    searchInput.focus();
    showResults(btn.dataset.quick);
  }));

  document.addEventListener("click", (e) => {
    if (searchResults && !searchResults.hidden &&
        !e.target.closest("#search-form")) hideResults();
    if (!e.target.closest("#engine-picker")) {
      const menu = $("#engine-menu");
      if (menu) menu.hidden = true;
    }
    if (!e.target.closest("#sort-picker") && !e.target.closest("#sort-menu")) {
      const menu = $("#sort-menu");
      if (menu) menu.hidden = true;
    }
  });

  /* ---------------- command palette ---------------- */
  const cmdk = $("#cmdk");
  const cmdkInput = $("#cmdk-input");
  const cmdkBody = $("#cmdk-body");
  let cmdkItems = [], cmdkActive = 0;

  const commands = [
    { key: "theme", name: "切换明暗主题", sub: "外观", icon: "i-moon" },
    { key: "top", name: "回到顶部", sub: "页面", icon: "i-arrow" },
    { key: "random", name: "随机打开一个站点", sub: "发现", icon: "i-sparkle" },
    { key: "tvbox", name: "TVBox 接口列表", sub: "页面", icon: "i-monitor", href: "/tvbox" },
    { key: "about", name: "关于本站", sub: "页面", icon: "i-globe", href: "/about" }
  ];
  if (window.NAV.loggedIn) {
    commands.unshift({ key: "admin", name: "进入后台管理", sub: "页面", icon: "i-admin", href: "/admin" });
    commands.push({ key: "add", name: "添加站点", sub: "操作", icon: "i-plus" });
  }

  function pickIcon(icon) {
    return '<svg class="ic"><use href="/static/icons.svg#' + icon + '"/></svg>';
  }

  function renderCmdk(q) {
    if (!cmdkBody) return;
    const needle = q.toLowerCase().trim();
    let html = "";
    cmdkItems = [];
    const hits = needle ? cards.filter((c) => c.dataset.search.indexOf(needle) !== -1).slice(0, 6) : [];
    if (hits.length) {
      html += '<div class="cmdk-group">站点</div>';
      hits.forEach((c) => {
        const img = c.querySelector(".card-icon img");
        html += '<button type="button" class="cmdk-item" data-href="' +
          c.querySelector(".card-main").getAttribute("href") + '"><span class="cmdk-ico">' +
          (img ? '<img src="' + img.getAttribute("src") + '" alt="">' : esc(c.querySelector(".icon-letter").textContent)) +
          '</span><span class="cmdk-main"><span class="cmdk-name">' + esc(c.dataset.title) +
          '</span><span class="cmdk-sub">' + esc(c.dataset.host) + '</span></span>' +
          '<span class="cmdk-key">↵</span></button>';
      });
    }
    if (needle) {
      const chits = $$(".side-cat").filter((c) =>
        c.querySelector(".cat-name").textContent.toLowerCase().indexOf(needle) !== -1).slice(0, 4);
      if (chits.length) {
        html += '<div class="cmdk-group">分类</div>';
        chits.forEach((c) => {
          html += '<button type="button" class="cmdk-item" data-cat="' + c.dataset.cat +
            '"><span class="cmdk-ico">' + c.querySelector(".cat-ico").textContent +
            '</span><span class="cmdk-main"><span class="cmdk-name">' +
            esc(c.querySelector(".cat-name").textContent) + '</span><span class="cmdk-sub">' +
            c.querySelector("em").textContent + ' 个站点</span></span></button>';
        });
      }
    }
    const cmds = needle
      ? commands.filter((c) => (c.name + c.sub).toLowerCase().indexOf(needle) !== -1)
      : commands;
    if (cmds.length) {
      html += '<div class="cmdk-group">命令</div>';
      cmds.forEach((c) => {
        html += '<button type="button" class="cmdk-item" data-cmd="' + c.key + '">' +
          '<span class="cmdk-ico">' + pickIcon(c.icon) + '</span><span class="cmdk-main">' +
          '<span class="cmdk-name">' + esc(c.name) + '</span><span class="cmdk-sub">' +
          esc(c.sub) + '</span></span></button>';
      });
    }
    if (needle) {
      html += '<div class="cmdk-group">全网</div><button type="button" class="cmdk-item" data-web="1">' +
        '<span class="cmdk-ico">' + pickIcon("i-search") + '</span><span class="cmdk-main">' +
        '<span class="cmdk-name">用 ' + esc(activeEngine.name) + ' 搜索 “' + esc(q) + '”</span>' +
        '<span class="cmdk-sub">新标签页打开</span></span></button>';
    }
    if (!html) html = '<div class="cmdk-hint">没有找到相关内容，按 Enter 去全网搜索</div>';
    cmdkBody.innerHTML = html;
    cmdkItems = $$(".cmdk-item", cmdkBody);
    cmdkActive = 0;
    cmdkItems.forEach((item, i) => {
      item.addEventListener("mouseenter", () => {
        cmdkActive = i;
        cmdkItems.forEach((it, j) => it.classList.toggle("active", j === i));
      });
      item.addEventListener("click", () => runCmdkItem(item, q));
    });
    if (cmdkItems[0]) cmdkItems[0].classList.add("active");
  }

  function runCmdkItem(item, q) {
    if (item.dataset.href) { window.open(item.dataset.href, "_blank", "noopener"); closeCmdk(); return; }
    if (item.dataset.cat) { setFilter("cat", item.dataset.cat); closeCmdk(); return; }
    if (item.dataset.web) { webSearch(q); closeCmdk(); return; }
    const cmd = item.dataset.cmd;
    closeCmdk();
    if (cmd === "theme") { applyTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark"); return; }
    if (cmd === "top") { window.scrollTo({ top: 0, behavior: "smooth" }); return; }
    if (cmd === "random") {
      const pool = cards.filter((c) => !c.classList.contains("is-hidden"));
      const pick = pool[Math.floor(Math.random() * pool.length)];
      if (pick) window.open(pick.querySelector(".card-main").getAttribute("href"), "_blank", "noopener");
      return;
    }
    if (cmd === "admin" || cmd === "tvbox" || cmd === "about") {
      window.location.href = { admin: "/admin", tvbox: "/tvbox", about: "/about" }[cmd];
      return;
    }
    if (cmd === "add") { openModal(); }
  }

  function openCmdk() {
    if (!cmdk) return;
    cmdk.hidden = false;
    document.body.style.overflow = "hidden";
    if (cmdkInput) { cmdkInput.value = ""; cmdkInput.focus(); }
    renderCmdk("");
  }
  function closeCmdk() {
    if (!cmdk) return;
    cmdk.hidden = true;
    document.body.style.overflow = "";
  }
  $$("[data-open-search]").forEach((btn) => btn.addEventListener("click", openCmdk));
  if (cmdkInput) {
    cmdkInput.addEventListener("input", () => renderCmdk(cmdkInput.value));
    cmdkInput.addEventListener("keydown", (e) => {
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        if (!cmdkItems.length) return;
        const dir = e.key === "ArrowDown" ? 1 : -1;
        cmdkActive = (cmdkActive + dir + cmdkItems.length) % cmdkItems.length;
        cmdkItems.forEach((it, i) => it.classList.toggle("active", i === cmdkActive));
        cmdkItems[cmdkActive].scrollIntoView({ block: "nearest" });
      } else if (e.key === "Enter") {
        e.preventDefault();
        if (cmdkItems[cmdkActive]) runCmdkItem(cmdkItems[cmdkActive], cmdkInput.value.trim());
        else if (cmdkInput.value.trim()) { webSearch(cmdkInput.value.trim()); closeCmdk(); }
      }
    });
  }
  $$("[data-cmdk-close]").forEach((el) => el.addEventListener("click", closeCmdk));
  document.addEventListener("keydown", (e) => {
    const isMac = navigator.platform.toLowerCase().indexOf("mac") !== -1;
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
      e.preventDefault();
      cmdk && cmdk.hidden ? openCmdk() : closeCmdk();
    } else if (e.key === "Escape" && cmdk && !cmdk.hidden) {
      closeCmdk();
    } else if (e.key === "/" && !e.metaKey && !e.ctrlKey &&
               !/input|textarea|select/i.test(document.activeElement.tagName)) {
      e.preventDefault();
      if (searchInput) searchInput.focus();
    }
  });
  $$("[data-shortcut]").forEach((el) => {
    if (navigator.platform.toLowerCase().indexOf("mac") === -1) el.textContent = "Ctrl K";
  });

  /* ---------------- quick add ---------------- */
  const modal = $("#link-modal");
  function openModal() {
    if (!modal) return;
    modal.hidden = false;
    document.body.style.overflow = "hidden";
    const url = modal.querySelector('input[name="url"]');
    if (url) setTimeout(() => url.focus(), 60);
  }
  function closeModal() {
    if (!modal) return;
    modal.hidden = true;
    document.body.style.overflow = "";
  }
  $$("[data-add-link]").forEach((btn) => btn.addEventListener("click", openModal));
  $$("[data-close-modal]").forEach((btn) => btn.addEventListener("click", closeModal));
  const quickForm = $("#quick-add-form");
  const quickFetch = $("#quick-fetch");
  if (quickFetch && quickForm) quickFetch.addEventListener("click", async () => {
    const url = quickForm.querySelector('input[name="url"]').value.trim();
    if (!url) { toast("先填写网址", "err"); return; }
    quickFetch.disabled = true;
    quickFetch.textContent = "抓取中…";
    try {
      const resp = await fetch("/admin/api/meta", {
        method: "POST", headers: { "Content-Type": "application/json", "X-CSRF-Token": window.NAV.csrf },
        body: JSON.stringify({ url })
      });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.msg || "抓取失败");
      if (data.meta.title) quickForm.querySelector('input[name="title"]').value = data.meta.title;
      if (data.meta.description) quickForm.querySelector('input[name="description"]').value = data.meta.description;
      toast("已抓取站点信息");
    } catch (err) { toast(err.message || "抓取失败", "err"); }
    finally { quickFetch.disabled = false; quickFetch.textContent = "抓取信息"; }
  });
  if (quickForm) quickForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const payload = Object.fromEntries(new FormData(quickForm).entries());
    const btn = quickForm.querySelector('button[type="submit"]');
    btn.disabled = true;
    try {
      const resp = await fetch("/admin/api/links", {
        method: "POST", headers: { "Content-Type": "application/json", "X-CSRF-Token": window.NAV.csrf },
        body: JSON.stringify(payload)
      });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.msg || "保存失败");
      toast("已添加站点");
      setTimeout(() => window.location.reload(), 400);
    } catch (err) { toast(err.message || "保存失败", "err"); btn.disabled = false; }
  });

  /* ---------------- notice / back top / misc ---------------- */
  $$(".notice-close").forEach((btn) => btn.addEventListener("click", () => {
    const line = btn.closest(".notice-line");
    if (line) { line.style.display = "none"; }
    try { sessionStorage.setItem("nav-notice-closed", "1"); } catch (e) {}
  }));
  if (document.body.classList.contains("has-fab")) { /* fab spacing handled by body class */ }

  const backTop = $("#back-top");
  if (backTop) {
    window.addEventListener("scroll", () => {
      backTop.classList.toggle("show", window.scrollY > 500);
    }, { passive: true });
    backTop.addEventListener("click", () => window.scrollTo({ top: 0, behavior: "smooth" }));
  }

  const fab = $("#fab-add");
  if (fab) document.body.classList.add("has-fab");

  /* ---------------- 卡片右键菜单 ---------------- */
  const ctxMenu = $("#ctx-menu");
  let ctxCard = null;
  let ctxOpenedAt = 0;

  function closeCtx() {
    if (!ctxMenu) return;
    ctxMenu.hidden = true;
    ctxMenu.classList.remove("show");
    ctxCard = null;
  }

  function openCtx(card, x, y) {
    if (!ctxMenu) return;
    ctxCard = card;
    ctxMenu.hidden = false;
    ctxMenu.classList.add("show");
    ctxOpenedAt = Date.now();
    const width = ctxMenu.offsetWidth || 176;
    const height = ctxMenu.offsetHeight || 220;
    ctxMenu.style.left = Math.max(8, Math.min(x, window.innerWidth - width - 10)) + "px";
    ctxMenu.style.top = Math.max(8, Math.min(y, window.innerHeight - height - 10)) + "px";
  }

  if (ctxMenu) {
    $$(".link-card").forEach((card) => {
      card.addEventListener("contextmenu", (e) => {
        e.preventDefault();
        openCtx(card, e.clientX, e.clientY);
      });
      let pressTimer = null;
      card.addEventListener("touchstart", (e) => {
        if (e.touches.length !== 1) return;
        const touch = e.touches[0];
        pressTimer = setTimeout(() => {
          pressTimer = null;
          openCtx(card, touch.clientX, touch.clientY);
          if (navigator.vibrate) navigator.vibrate(12);
        }, 520);
      }, { passive: true });
      const cancelPress = () => { if (pressTimer) { clearTimeout(pressTimer); pressTimer = null; } };
      card.addEventListener("touchmove", cancelPress, { passive: true });
      card.addEventListener("touchcancel", cancelPress, { passive: true });
      card.addEventListener("touchend", cancelPress, { passive: true });
    });

    document.addEventListener("click", (e) => {
      if (ctxMenu.hidden) return;
      if (!e.target.closest("#ctx-menu")) closeCtx();
    }, true);
    document.addEventListener("scroll", closeCtx, { passive: true, capture: true });
    window.addEventListener("resize", closeCtx);
    document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeCtx(); });
    document.addEventListener("click", (e) => {
      if (Date.now() - ctxOpenedAt < 900 && e.target.closest(".link-card")) {
        e.preventDefault(); e.stopPropagation(); ctxOpenedAt = 0;
      }
    }, true);

    ctxMenu.addEventListener("click", async (e) => {
      const btn = e.target.closest("[data-ctx]");
      if (!btn || !ctxCard) return;
      const action = btn.dataset.ctx;
      const card = ctxCard;
      const url = card.dataset.url || "";
      const id = Number(card.dataset.id);
      closeCtx();
      if (action === "open") {
        const href = card.querySelector(".card-main")?.getAttribute("href") || url;
        window.open(href, "_blank", "noopener");
      } else if (action === "copy") {
        try {
          await navigator.clipboard.writeText(url);
          toast("链接已复制");
        } catch (err) {
          const ta = document.createElement("textarea");
          ta.value = url; ta.style.position = "fixed"; ta.style.opacity = "0";
          document.body.appendChild(ta); ta.select(); document.execCommand("copy"); ta.remove();
          toast("链接已复制");
        }
      } else if (action === "qr") {
        const modal = $("#qr-modal");
        $("#qr-title").textContent = card.dataset.title || "扫码打开";
        $("#qr-host").textContent = card.dataset.host || url;
        $("#qr-image").innerHTML = '<img alt="二维码" src="/qr?text=' + encodeURIComponent(url) + '">';
        $("#qr-copy").onclick = () => {
          navigator.clipboard.writeText(url).then(() => toast("链接已复制")).catch(() => {});
        };
        modal.hidden = false;
        document.body.classList.add("modal-open");
      } else if (action === "edit" && window.NAV.isAdmin) {
        $("#ce-id").value = id;
        $("#ce-title").value = card.dataset.title || "";
        $("#ce-url").value = url;
        $("#ce-desc").value = card.dataset.desc || "";
        $("#ce-private").checked = card.dataset.private === "1";
        $("#card-edit-modal").hidden = false;
        document.body.classList.add("modal-open");
        setTimeout(() => $("#ce-title").focus(), 80);
      } else if (action === "delete" && window.NAV.isAdmin) {
        if (!confirm("确定删除「" + (card.dataset.title || "这个链接") + "」？删除后不可恢复。")) return;
        try {
          const resp = await fetch("/admin/api/links/" + id, {
            method: "DELETE", headers: { "X-CSRF-Token": window.NAV.csrf }
          });
          const data = await resp.json().catch(() => ({}));
          if (!resp.ok) throw new Error(data.msg || "删除失败");
          card.style.transition = "opacity .25s, transform .25s";
          card.style.opacity = "0"; card.style.transform = "scale(.96)";
          setTimeout(() => card.remove(), 260);
          toast("链接已删除");
        } catch (err) { toast(err.message || "删除失败", "err"); }
      }
    });

    $$("[data-modal-close]").forEach((btn) => btn.addEventListener("click", () => {
      const modal = btn.closest(".modal");
      if (modal) modal.hidden = true;
      document.body.classList.remove("modal-open");
    }));
    $$(".modal").forEach((modal) => modal.addEventListener("click", (e) => {
      if (e.target === modal) { modal.hidden = true; document.body.classList.remove("modal-open"); }
    }));
    document.addEventListener("keydown", (e) => {
      if (e.key !== "Escape") return;
      const open = $$(".modal").filter((m) => !m.hidden).pop();
      if (open) { open.hidden = true; document.body.classList.remove("modal-open"); }
    });

    const editForm = $("#card-edit-form");
    if (editForm) editForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const id = Number($("#ce-id").value);
      const card = document.querySelector('.link-card[data-id="' + id + '"]');
      const btn = $("#ce-save");
      btn.disabled = true;
      try {
        const resp = await fetch("/admin/api/links/" + id, {
          method: "PUT",
          headers: { "Content-Type": "application/json", "X-CSRF-Token": window.NAV.csrf },
          body: JSON.stringify({
            title: $("#ce-title").value.trim(),
            url: $("#ce-url").value.trim(),
            description: $("#ce-desc").value.trim(),
            is_private: $("#ce-private").checked ? 1 : 0,
            category_id: Number(card?.dataset.cat || 0),
            sort: Number(card?.dataset.sort || 0)
          })
        });
        const data = await resp.json().catch(() => ({}));
        if (!resp.ok) throw new Error(data.msg || "保存失败");
        toast("链接已更新");
        $("#card-edit-modal").hidden = true;
        document.body.classList.remove("modal-open");
        setTimeout(() => window.location.reload(), 450);
      } catch (err) {
        toast(err.message || "保存失败", "err");
        btn.disabled = false;
      }
    });
  }

  const toastParam = qs("toast");
  if (toastParam) toast(decodeURIComponent(toastParam));

  applyFilters();
})();
