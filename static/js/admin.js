/* 有云导航 · 管理控制台 */
(() => {
  'use strict';
  const A = window.ADMIN || {};
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
  const esc = (v) => String(v ?? '').replace(/[&<>"']/g, c => (
    {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const STATUS = {ok: '正常', dead: '打不开', '403': '拒绝访问', '404': '已失效',
                  error: '服务器错误', other: '其他', unknown: '未检测'};

  async function api(url, opts = {}) {
    const headers = Object.assign({'X-CSRF-Token': A.csrf || ''}, opts.headers || {});
    let body = opts.body;
    if (opts.json !== undefined) {
      headers['Content-Type'] = 'application/json';
      body = JSON.stringify(opts.json);
      opts.method = opts.method || 'POST';
    }
    const res = await fetch(url, {...opts, headers, body});
    let data;
    try { data = await res.json(); } catch (e) { data = {code: 1, msg: `请求失败 (${res.status})`}; }
    if (!res.ok || data.code === 1) throw new Error(data.msg || `请求失败 (${res.status})`);
    return data;
  }

  function toast(msg, type = 'ok', ms = 3200) {
    const box = $('#toasts');
    if (!box) return;
    const el = document.createElement('div');
    el.className = `toast ${type}`;
    el.innerHTML = `<span class="toast-dot"></span><span>${esc(msg)}</span>`;
    box.appendChild(el);
    requestAnimationFrame(() => el.classList.add('show'));
    setTimeout(() => { el.classList.remove('show'); setTimeout(() => el.remove(), 220); }, ms);
  }

  function openModal(id) {
    const m = document.getElementById(id);
    if (!m) return;
    m.hidden = false;
    document.body.classList.add('modal-open');
    const focus = m.querySelector('input:not([type=hidden]), select, textarea');
    if (focus) setTimeout(() => focus.focus(), 60);
  }
  function closeModal(id) {
    const m = document.getElementById(id);
    if (!m) return;
    m.hidden = true;
    if (!$$('.modal:not([hidden])').length) document.body.classList.remove('modal-open');
  }

  function confirmBox(title, desc, okText = '确认删除') {
    return new Promise(resolve => {
      $('#confirm-title').textContent = title;
      $('#confirm-desc').textContent = desc;
      const ok = $('#confirm-ok');
      ok.textContent = okText;
      let done = false;
      const finish = (v) => { if (done) return; done = true; ok.removeEventListener('click', yes); ok.removeEventListener('close', no); resolve(v); };
      const yes = () => { finish(true); closeModal('confirm-modal'); };
      const no = () => finish(false);
      ok.addEventListener('click', yes);
      ok.addEventListener('close', no);
      openModal('confirm-modal');
      const panel = $('#confirm-modal .modal-panel');
      panel.dataset.resolve = '1';
      if (!panel.dataset.bound) {
        panel.dataset.bound = '1';
        panel.addEventListener('click', e => {
          if (e.target.closest('[data-close="confirm-modal"]') && !done) finish(false);
        });
      }
    });
  }

  async function copyText(text, msg = '已复制') {
    try {
      await navigator.clipboard.writeText(text);
      toast(msg);
    } catch (e) {
      const ta = document.createElement('textarea');
      ta.value = text; ta.style.position = 'fixed'; ta.style.opacity = '0';
      document.body.appendChild(ta); ta.select();
      document.execCommand('copy'); ta.remove();
      toast(msg);
    }
  }

  function money(n) { return Number(n || 0).toLocaleString('zh-CN'); }
  function timeText(ts) {
    if (!ts) return '—';
    if (typeof ts === 'string') return ts.slice(0, 16).replace('T', ' ');
    const d = new Date(ts * 1000);
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')} ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
  }

  // Global click bindings
  document.addEventListener('click', async (e) => {
    const closer = e.target.closest('[data-close]');
    if (closer) { closeModal(closer.dataset.close); return; }
    if (e.target.closest('#admin-menu-btn')) {
      $('.admin-side')?.classList.add('open');
      $('#admin-scrim')?.classList.add('show');
      return;
    }
    if (e.target.closest('#admin-scrim')) {
      $('.admin-side')?.classList.remove('open');
      $('#admin-scrim')?.classList.remove('show');
      return;
    }
    const copyEl = e.target.closest('[data-copy]');
    if (copyEl) { copyText(copyEl.dataset.copy); return; }
    if (e.target.classList.contains('modal') && !e.target.closest('.modal-panel')) {
      closeModal(e.target.id);
    }
  });
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      const open = $$('.modal:not([hidden])').pop();
      if (open) closeModal(open.id);
    }
  });

  // ---------------- pages ----------------
  const page = A.page || document.body.dataset.page;

  if (page === 'dashboard') initDashboard();
  if (page === 'links') initLinks();
  if (page === 'categories') initCategories();
  if (page === 'health') initHealth();
  if (page === 'import') initImport();
  if (page === 'settings') initSettings();
  if (page === 'security') initSecurity();
  if (page === 'api') initApi();
  if (page === 'backup') initBackup();

  function initDashboard() {
    $$('[data-count]').forEach(el => {
      const target = Number(el.dataset.count || 0);
      if (!target) return;
      let start = null;
      const dur = 700;
      const step = (t) => {
        if (!start) start = t;
        const p = Math.min(1, (t - start) / dur);
        el.textContent = money(Math.round(target * (1 - Math.pow(1 - p, 3))));
        if (p < 1) requestAnimationFrame(step);
      };
      requestAnimationFrame(step);
    });
  }

  // ---------------- links ----------------
  function initLinks() {
    const state = {page: 1, q: '', category: '', status: '', pages: 1};
    let items = [];
    const tbody = $('#links-body');
    const cats = A.categories || [];

    function fillCategories() {
      const sel = $('#link-category');
      if (!sel) return;
      sel.innerHTML = cats.map(c => `<option value="${c.id}">${esc(c.icon || '📁')} ${esc(c.name)}</option>`).join('');
    }
    fillCategories();

    function icon(l) {
      const letter = esc((l.title || '?').slice(0, 1).toUpperCase());
      if (!l.icon_url) return `<span class="mini-icon">${letter}</span>`;
      return `<img loading="lazy" src="${esc(l.icon_url)}" alt="" onerror="this.style.display='none';this.parentNode.classList.add('fallback')"><span class="mini-icon">${letter}</span>`;
    }

    function render() {
      if (!tbody) return;
      if (!items.length) {
        tbody.innerHTML = `<tr><td colspan="6" class="empty">没有匹配的链接</td></tr>`;
      } else {
        tbody.innerHTML = items.map(l => `
          <tr>
            <td><div class="cell-title"><span class="favicon">${icon(l)}</span><div><strong>${esc(l.title)}</strong><small>${esc(l.description || '—')}</small></div></div></td>
            <td><div class="url-cell"><span>${esc(l.url)}</span><button class="tiny-btn" data-copy-url="${esc(l.url)}" title="复制链接"><svg class="ic"><use href="/static/icons.svg#i-copy"/></svg></button></div></td>
            <td><span class="tag">${esc(l.category_name || '未分类')}</span>${l.is_private ? '<span class="tag private">私有</span>' : ''}</td>
            <td><span class="status-badge status-${esc(l.status || 'unknown')}">${esc(STATUS[l.status] || l.status || '未检测')}</span></td>
            <td class="num">${money(l.clicks)}</td>
            <td><div class="row-actions">
              <button class="icon-btn sm" data-edit="${l.id}" title="编辑"><svg class="ic"><use href="/static/icons.svg#i-edit"/></svg></button>
              <button class="icon-btn sm danger" data-del="${l.id}" title="删除"><svg class="ic"><use href="/static/icons.svg#i-trash"/></svg></button>
            </div></td>
          </tr>`).join('');
      }
      $('#link-count').textContent = `共 ${money(state.total || items.length)} 条`;
      $('#link-page').textContent = `${state.page} / ${state.pages}`;
      $('#link-prev').disabled = state.page <= 1;
      $('#link-next').disabled = state.page >= state.pages;
    }

    async function load() {
      const q = new URLSearchParams({page: state.page, q: state.q, category: state.category, status: state.status});
      tbody.innerHTML = `<tr><td colspan="6" class="empty">加载中…</td></tr>`;
      try {
        const data = await api(`/admin/api/links?${q}`);
        items = data.items || [];
        state.total = data.total;
        state.pages = data.pages || 1;
        render();
      } catch (e) {
        tbody.innerHTML = `<tr><td colspan="6" class="empty">${esc(e.message)}</td></tr>`;
      }
    }

    let timer;
    $('#link-q')?.addEventListener('input', e => {
      clearTimeout(timer);
      timer = setTimeout(() => { state.q = e.target.value.trim(); state.page = 1; load(); }, 260);
    });
    $('#link-cat')?.addEventListener('change', e => {
      state.category = e.target.value; state.page = 1; load();
    });
    $('#link-status')?.addEventListener('change', e => {
      state.status = e.target.value; state.page = 1; load();
    });
    $('#link-prev')?.addEventListener('click', () => { if (state.page > 1) { state.page--; load(); } });
    $('#link-next')?.addEventListener('click', () => { if (state.page < state.pages) { state.page++; load(); } });

    function resetForm(l = null) {
      $('#link-form').reset();
      $('#link-id').value = l ? l.id : '';
      $('#link-modal-title').textContent = l ? '编辑链接' : '新增链接';
      if (l) {
        $('#link-title').value = l.title || '';
        $('#link-url').value = l.url || '';
        $('#link-desc').value = l.description || '';
        $('#link-icon').value = l.icon_url || '';
        $('#link-sort').value = l.sort || 0;
        $('#link-category').value = l.category_id;
        $('#link-tags').value = (l.tags || []).join(', ');
        $('#link-private').checked = !!l.is_private;
      }
      $('#link-preview').innerHTML = '';
    }

    $('#link-add')?.addEventListener('click', () => { resetForm(); openModal('link-modal'); });
    $('#links-body')?.addEventListener('click', async e => {
      const ed = e.target.closest('[data-edit]');
      if (ed) {
        const l = items.find(x => String(x.id) === ed.dataset.edit);
        if (l) { resetForm(l); openModal('link-modal'); }
        return;
      }
      const del = e.target.closest('[data-del]');
      if (del) {
        const l = items.find(x => String(x.id) === del.dataset.del);
        if (!(await confirmBox('删除链接', `确定删除「${l?.title || ''}」？此操作不可撤销。`))) return;
        try { await api(`/admin/api/links/${del.dataset.del}`, {method: 'DELETE'}); toast('链接已删除'); load(); }
        catch (err) { toast(err.message, 'error'); }
      }
      const cp = e.target.closest('[data-copy-url]');
      if (cp) copyText(cp.dataset.copyUrl, '链接已复制');
    });

    $('#link-fetch')?.addEventListener('click', async () => {
      const url = $('#link-url').value.trim();
      if (!url) return toast('请先填写链接地址', 'warn');
      const btn = $('#link-fetch'); btn.disabled = true; btn.classList.add('loading');
      try {
        const d = await api('/admin/api/meta', {json: {url}});
        const m = d.meta || {};
        if (m.title && !$('#link-title').value.trim()) $('#link-title').value = m.title;
        if (m.description && !$('#link-desc').value.trim()) $('#link-desc').value = m.description;
        if (m.icon_url) $('#link-icon').value = m.icon_url;
        if (m.title) $('#link-title').value = $('#link-title').value || m.title;
        $('#link-preview').innerHTML = `<img src="${esc(m.icon_url || '/favicon/0')}" alt=""> <span>${esc(m.title || '已抓取')}</span>`;
        toast('已抓取站点信息');
      } catch (e) { toast(e.message, 'error'); }
      finally { btn.disabled = false; btn.classList.remove('loading'); }
    });

    $('#link-save')?.addEventListener('click', async () => {
      const id = $('#link-id').value;
      const payload = {
        title: $('#link-title').value.trim(),
        url: $('#link-url').value.trim(),
        description: $('#link-desc').value.trim(),
        icon_url: $('#link-icon').value.trim(),
        category_id: Number($('#link-category').value || 0),
        sort: Number($('#link-sort').value || 0),
        is_private: $('#link-private').checked ? 1 : 0,
        tags: $('#link-tags').value.split(/[,，]/).map(x => x.trim()).filter(Boolean)
      };
      if (!payload.title) return toast('请填写标题', 'warn');
      if (!payload.url) return toast('请填写链接地址', 'warn');
      const btn = $('#link-save'); btn.disabled = true;
      try {
        if (id) await api(`/admin/api/links/${id}`, {method: 'PUT', json: payload});
        else await api('/admin/api/links', {json: payload});
        toast(id ? '链接已更新' : '链接已创建');
        closeModal('link-modal'); load();
      } catch (e) { toast(e.message, 'error'); }
      finally { btn.disabled = false; }
    });

    load();
  }

  // ---------------- categories ----------------
  function initCategories() {
    /* emoji 选择面板 */
    const EMOJI_SETS = [
      ["常用", ["📁","⭐","🔥","🚀","💡","🎯","📌","🏷️","🔗","🌐","⚡","✨","🎁","📊","📈","🧩","🛠️","🔧","🧪","📝","📚","🗂️","💼","🎨"]],
      ["云与服务器", ["☁️","🖥️","🗄️","🌍","🔒","🛡️","⚙️","📡","🧰","💾","🔌","🛰️","🧱","📦"]],
      ["AI 与开发", ["🤖","🧠","🐙","💻","⌨️","🧑‍💻","📟","🔬","🧮","🐍","⚛️","🪄","🧬","🔍"]],
      ["影音娱乐", ["🎬","🎵","🎧","📺","🎮","🍿","🎤","📻","🎹","🥁","🎼","📷","🎞️","🕹️"]],
      ["社交与账号", ["💬","📱","✉️","👥","🧑‍🤝‍🧑","🪪","🔑","🎫","🏠","📮","🤝","🫂"]],
      ["生活与工具", ["📅","⏰","🧭","🗺️","☀️","🌙","🌤️","🍎","☕","🛒","💰","💳","🏦","📉"]],
      ["其他", ["❤️","💎","🌈","🎈","🎉","🏆","🥇","🔔","📢","🧲","🪶","🌱","🍀","🕊️"]],
    ];
    const iconInput = $('#cat-icon'), iconBtn = $('#cat-icon-btn'), iconPop = $('#cat-icon-pop');
    if (iconPop) {
      iconPop.innerHTML = EMOJI_SETS.map(([name, list]) =>
        `<span class="emoji-cat">${name}</span>` + list.map(e => `<button type="button" data-emoji="${e}">${e}</button>`).join('')
      ).join('');
      const togglePop = (show) => {
        const next = show === undefined ? iconPop.hidden : show;
        iconPop.hidden = !next;
        iconBtn?.classList.toggle('active', next);
        if (next) {
          const r = iconBtn.getBoundingClientRect();
          const w = Math.min(340, window.innerWidth - 16);
          let left = r.left;
          if (left + w > window.innerWidth - 8) left = window.innerWidth - w - 8;
          if (left < 8) left = 8;
          const h = iconPop.offsetHeight || 248;
          let top = r.bottom + 6;
          if (top + h > window.innerHeight - 8) top = Math.max(8, r.top - h - 6);
          Object.assign(iconPop.style, {left: left + 'px', top: top + 'px'});
        }
      };
      iconBtn?.addEventListener('click', (e) => { e.preventDefault(); togglePop(); });
      iconPop.addEventListener('click', (e) => {
        const b = e.target.closest('button[data-emoji]');
        if (!b) return;
        if (iconInput) iconInput.value = b.dataset.emoji;
        togglePop(false);
      });
      document.addEventListener('click', (e) => {
        if (!iconPop.hidden && !iconPop.contains(e.target) && e.target !== iconBtn && !iconBtn?.contains(e.target)) togglePop(false);
      });
      document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !iconPop.hidden) togglePop(false); });
    }
    function resetForm(c = null) {
      $('#cat-form').reset();
      $('#cat-id').value = c ? c.id : '';
      $('#cat-modal-title').textContent = c ? '编辑分类' : '新增分类';
      if (c) {
        $('#cat-name').value = c.name || '';
        $('#cat-icon').value = c.icon || '📁';
        $('#cat-color').value = c.color || '';
        $('#cat-desc').value = c.description || '';
        $('#cat-sort').value = c.sort || 0;
        $('#cat-parent').value = c.parent_id || 0;
        $('#cat-private').checked = !!c.is_private;
        $('#cat-collapsed').checked = !!c.is_collapsed;
      }
      const editingId = c ? String(c.id) : '';
      const subtreeHeight = c ? Number(c.height || 1) : 1;
      $$('#cat-parent option').forEach(opt => {
        if (!opt.value || opt.value === '0') { opt.disabled = false; return; }
        const level = Number(opt.dataset.level || 1);
        const path = (opt.dataset.path || '').split(',');
        const isSelfOrDescendant = editingId && (opt.value === editingId || path.includes(editingId));
        opt.disabled = !!isSelfOrDescendant || level + subtreeHeight > 5;
      });
      const parentSelect = $('#cat-parent');
      if (parentSelect && parentSelect.selectedOptions[0]?.disabled) parentSelect.value = '0';
    }
    $('#cat-add')?.addEventListener('click', () => { resetForm(); openModal('cat-modal'); });
    $$('[data-cat-edit]').forEach(btn => btn.addEventListener('click', async () => {
      try {
        const d = await api('/admin/api/categories');
        const c = (d.items || []).find(x => String(x.id) === btn.dataset.catEdit);
        if (c) { resetForm(c); openModal('cat-modal'); }
      } catch (e) { toast(e.message, 'error'); }
    }));
    $('#cat-save')?.addEventListener('click', async () => {
      const id = $('#cat-id').value;
      const payload = {
        name: $('#cat-name').value.trim(),
        icon: $('#cat-icon').value.trim() || '📁',
        color: $('#cat-color').value.trim(),
        description: $('#cat-desc').value.trim(),
        sort: Number($('#cat-sort').value || 0),
        parent_id: Number($('#cat-parent').value || 0),
        is_private: $('#cat-private').checked ? 1 : 0,
        is_collapsed: $('#cat-collapsed').checked ? 1 : 0
      };
      if (!payload.name) return toast('请填写分类名称', 'warn');
      try {
        if (id) await api(`/admin/api/categories/${id}`, {method: 'PUT', json: payload});
        else await api('/admin/api/categories', {json: payload});
        toast(id ? '分类已更新' : '分类已创建');
        closeModal('cat-modal');
        setTimeout(() => location.reload(), 350);
      } catch (e) { toast(e.message, 'error'); }
    });
    $$('[data-cat-del]').forEach(btn => btn.addEventListener('click', async () => {
      if (!(await confirmBox('删除分类', '请先移除该分类下的链接和子分类，再执行删除。'))) return;
      try {
        await api(`/admin/api/categories/${btn.dataset.catDel}`, {method: 'DELETE'});
        toast('分类已删除');
        setTimeout(() => location.reload(), 350);
      } catch (e) { toast(e.message, 'error'); }
    }));
  }

  // ---------------- health ----------------
  function initHealth() {
    async function refresh() {
      try {
        const d = await api('/admin/api/health/status');
        Object.entries(d.counts || {}).forEach(([k, n]) => {
          const el = document.getElementById(`hc-${k}`);
          if (el) el.textContent = money(n);
        });
        if ($('#health-last')) $('#health-last').textContent = d.last ? `最近检测 ${timeText(d.last)}` : '尚未检测';
      } catch (e) { /* ignore */ }
    }
    refresh();
    $('#health-run')?.addEventListener('click', async () => {
      const btn = $('#health-run'); btn.disabled = true; btn.classList.add('loading');
      try {
        await api('/admin/api/health/run', {json: {limit: 60}});
        toast('检测已开始，稍后自动刷新');
        setTimeout(() => location.reload(), 5000);
      } catch (e) { toast(e.message, 'error'); btn.disabled = false; btn.classList.remove('loading'); }
    });
    $$('[data-recheck]').forEach(btn => btn.addEventListener('click', async () => {
      btn.disabled = true;
      try {
        const d = await api(`/admin/api/health/check/${btn.dataset.recheck}`, {method: 'POST'});
        toast(`复检完成：${d.label}`);
        setTimeout(() => location.reload(), 450);
      } catch (e) { toast(e.message, 'error'); btn.disabled = false; }
    }));
  }

  // ---------------- import ----------------
  function initImport() {
    const input = $('#import-file');
    const name = $('#file-name');
    input?.addEventListener('change', () => {
      name.textContent = input.files[0] ? `${input.files[0].name} · ${(input.files[0].size / 1024).toFixed(0)} KB` : '';
      $('#dropzone')?.classList.toggle('has-file', !!input.files[0]);
    });
    const dz = $('#dropzone');
    ['dragenter', 'dragover'].forEach(ev => dz?.addEventListener(ev, e => { e.preventDefault(); dz.classList.add('over'); }));
    ['dragleave', 'drop'].forEach(ev => dz?.addEventListener(ev, e => { e.preventDefault(); dz.classList.remove('over'); }));
    dz?.addEventListener('drop', e => {
      if (e.dataTransfer.files.length) {
        input.files = e.dataTransfer.files;
        input.dispatchEvent(new Event('change'));
      }
    });
    $('#import-form')?.addEventListener('submit', async e => {
      e.preventDefault();
      if (!input.files.length) return toast('请选择要导入的文件', 'warn');
      const fd = new FormData(e.target);
      const btn = $('#import-submit'); btn.disabled = true; btn.classList.add('loading');
      const result = $('#import-result'); result.hidden = true;
      try {
        const d = await api('/admin/api/import', {method: 'POST', body: fd});
        const r = d.result || {};
        result.hidden = false;
        result.className = 'import-result success';
        result.innerHTML = `<strong>导入完成</strong><p>新增 ${money(r.added)} 条，跳过 ${money(r.skipped)} 条，新增分类 ${money(r.categories || 0)} 个${r.classified ? `，智能归类 ${money(r.classified)} 条` : ''}。</p><a class="btn ghost sm" href="/admin/links">查看链接</a>`;
        toast('导入完成');
      } catch (err) {
        result.hidden = false; result.className = 'import-result error';
        result.innerHTML = `<strong>导入失败</strong><p>${esc(err.message)}</p>`;
        toast(err.message, 'error');
      } finally { btn.disabled = false; btn.classList.remove('loading'); }
    });
  }

  // ---------------- settings ----------------
  function initSettings() {
    const form = $('#settings-form');
    if (!form) return;
    form.addEventListener('submit', e => e.preventDefault());
    // 高度预设按钮
    $$('.preset-row').forEach(row => {
      const target = $(`[data-setting="${row.dataset.target}"]`);
      const sync = () => {
        if (!target) return;
        $$('button', row).forEach(b => b.classList.toggle('on', b.dataset.val === String(target.value || '0')));
      };
      row.addEventListener('click', e => {
        const b = e.target.closest('button[data-val]');
        if (!b || !target) return;
        target.value = b.dataset.val;
        target.closest('.setting-row')?.classList.add('dirty');
        sync();
      });
      target?.addEventListener('input', sync);
      sync();
    });
    $$('[data-setting]', form).forEach(el => {
      el.addEventListener('input', () => el.closest('.setting-row')?.classList.add('dirty'));
      el.addEventListener('change', () => el.closest('.setting-row')?.classList.add('dirty'));
    });
    $('#settings-save')?.addEventListener('click', async () => {
      const payload = {};
      $$('[data-setting]', form).forEach(el => {
        payload[el.dataset.setting] = el.type === 'checkbox' ? (el.checked ? '1' : '0') : el.value;
      });
      for (const key of ['search_engines', 'slides_json', 'tvbox_json']) {
        if (!(key in payload)) continue;
        try { JSON.parse(payload[key] || '[]'); }
        catch (e) { return toast(`${key} 不是合法 JSON，请检查格式`, 'error', 5000); }
      }
      const btn = $('#settings-save'); btn.disabled = true; btn.classList.add('loading');
      try {
        await api('/admin/api/settings', {json: payload});
        toast('设置已保存');
        $$('.setting-row.dirty').forEach(x => x.classList.remove('dirty'));
      } catch (e) { toast(e.message, 'error'); }
      finally { btn.disabled = false; btn.classList.remove('loading'); }
    });
    $$('[data-test-notify]').forEach(btn => btn.addEventListener('click', async () => {
      btn.disabled = true;
      try { const d = await api('/admin/api/health/notify-test', {method: 'POST'}); toast(d.msg || '已发送'); }
      catch (e) { toast(e.message, 'error'); }
      finally { btn.disabled = false; }
    }));
  }

  // ---------------- security ----------------
  function initSecurity() {
    $('#nickname-form')?.addEventListener('submit', async e => {
      e.preventDefault();
      const f = e.target;
      const nickname = f.nickname.value.trim();
      if (nickname.length > 24) return toast('昵称最多 24 个字符', 'warn');
      const btn = f.querySelector('button[type=submit]');
      btn.disabled = true;
      try {
        const d = await api('/admin/api/nickname', {json: {nickname}});
        const shown = (d.nickname || '').trim() || ($('#account-login')?.textContent || '').trim();
        f.nickname.value = d.nickname || '';
        $$('.admin-user .avatar').forEach(el => { el.textContent = shown[0].toUpperCase(); });
        $$('.admin-user > span:last-child').forEach(el => { el.textContent = shown; });
        toast(d.nickname ? '昵称已更新' : '已清空昵称，将显示用户名');
      } catch (err) { toast(err.message, 'error'); }
      finally { btn.disabled = false; }
    });

    $('#username-form')?.addEventListener('submit', async e => {
      e.preventDefault();
      const f = e.target;
      const username = f.username.value.trim();
      if (username.length < 2 || username.length > 32) return toast('用户名需要 2-32 个字符', 'warn');
      if (/\s/.test(username)) return toast('用户名不能包含空格', 'warn');
      if (username === ($('#account-username')?.textContent || '').trim()) return toast('新用户名与当前用户名相同', 'warn');
      const btn = f.querySelector('button[type=submit]');
      btn.disabled = true;
      try {
        const d = await api('/admin/api/username', {json: {username, password: f.password.value}});
        const name = d.username || username;
        const nick = ($('#nickname-form')?.nickname?.value || '').trim();
        const shown = nick || name;
        $('#account-username').textContent = name;
        $('#account-login').textContent = name;
        f.username.value = name;
        f.password.value = '';
        $$('.admin-user .avatar').forEach(el => { el.textContent = shown[0].toUpperCase(); });
        $$('.admin-user > span:last-child').forEach(el => { el.textContent = shown; });
        toast('用户名已更新');
      } catch (err) { toast(err.message, 'error'); }
      finally { btn.disabled = false; }
    });

    $('#password-form')?.addEventListener('submit', async e => {
      e.preventDefault();
      const f = e.target;
      const btn = f.querySelector('button[type=submit]');
      btn.disabled = true;
      try {
        await api('/admin/api/password', {json: {
          current: f.current.value, new: f.password.value, confirm: f.confirm.value
        }});
        toast('密码已更新，其他设备已下线');
        f.reset();
      } catch (err) { toast(err.message, 'error'); }
      finally { btn.disabled = false; }
    });

    let totpData = null;
    $('#totp-init')?.addEventListener('click', async () => {
      try {
        totpData = await api('/admin/api/totp/init', {method: 'POST'});
        $('#totp-qr').innerHTML = `<img src="${totpData.qr}" alt="TOTP 二维码">`;
        $('#totp-secret').textContent = totpData.secret;
        $('#backup-codes').hidden = false;
        $('#backup-codes').innerHTML = `<strong>备用恢复码</strong><div class="codes">${(totpData.codes || []).map(c => `<code>${esc(c)}</code>`).join('')}</div><small>每个只能用一次，请与密码分开保存</small>`;
        openModal('totp-modal');
      } catch (e) { toast(e.message, 'error'); }
    });
    $('#totp-enable')?.addEventListener('click', async () => {
      if (!totpData) return;
      const code = $('#totp-code').value.trim();
      if (code.length !== 6) return toast('请输入 6 位验证码', 'warn');
      try {
        await api('/admin/api/totp/enable', {json: {secret: totpData.secret, code, codes: totpData.codes}});
        toast('两步验证已开启');
        setTimeout(() => location.reload(), 500);
      } catch (e) { toast(e.message, 'error'); }
    });
    $('#totp-disable')?.addEventListener('click', async () => {
      const pwd = window.prompt('请输入当前密码以关闭两步验证：');
      if (!pwd) return;
      try {
        await api('/admin/api/totp/disable', {json: {password: pwd}});
        toast('两步验证已关闭');
        setTimeout(() => location.reload(), 500);
      } catch (e) { toast(e.message, 'error'); }
    });
    $$('[data-kill-session]').forEach(btn => btn.addEventListener('click', async () => {
      if (!(await confirmBox('踢出会话', '该设备将立即退出登录，确定继续？', '踢下线'))) return;
      try {
        await api(`/admin/api/sessions/${encodeURIComponent(btn.dataset.killSession)}`, {method: 'DELETE'});
        toast('会话已下线');
        btn.closest('tr')?.remove();
      } catch (e) { toast(e.message, 'error'); }
    }));
  }

  // ---------------- API & shares ----------------
  function initApi() {
    api('/admin/api/categories').then(d => {
      const sel = $('#share-category');
      if (!sel) return;
      sel.innerHTML = '<option value="0">全部分类</option>' + (d.items || []).map(c =>
        `<option value="${c.id}">${esc(c.name)} (${c.n})</option>`).join('');
    }).catch(() => {});
    $('#token-add')?.addEventListener('click', () => {
      $('#token-create-step').hidden = false;
      $('#token-result-step').hidden = true;
      $('#token-name').value = '';
      openModal('token-modal');
    });
    $('#token-create')?.addEventListener('click', async () => {
      const name = $('#token-name').value.trim() || '默认令牌';
      try {
        const d = await api('/admin/api/tokens', {json: {name}});
        $('#token-create-step').hidden = true;
        $('#token-result-step').hidden = false;
        $('#token-value').textContent = d.token;
        toast('令牌已创建');
      } catch (e) { toast(e.message, 'error'); }
    });
    $('#token-copy')?.addEventListener('click', () => copyText($('#token-value').textContent, '令牌已复制'));
    $$('[data-token-del]').forEach(btn => btn.addEventListener('click', async () => {
      if (!(await confirmBox('删除令牌', '使用该令牌的客户端将立即失去访问权限。'))) return;
      try {
        await api(`/admin/api/tokens/${btn.dataset.tokenDel}`, {method: 'DELETE'});
        toast('令牌已删除');
        btn.closest('tr')?.remove();
      } catch (e) { toast(e.message, 'error'); }
    }));
    $('#share-form')?.addEventListener('submit', async e => {
      e.preventDefault();
      const f = e.target;
      try {
        const d = await api('/admin/api/share', {json: {
          category_id: Number(f.category_id.value || 0), days: Number(f.days.value || 0)
        }});
        $('#share-result').hidden = false;
        $('#share-url').value = d.url;
        toast('分享链接已生成');
      } catch (err) { toast(err.message, 'error'); }
    });
    $('#share-copy')?.addEventListener('click', () => copyText($('#share-url').value, '分享链接已复制'));
  }

  function initBackup() {
    // links are plain downloads; nothing to wire up.
  }
})();
