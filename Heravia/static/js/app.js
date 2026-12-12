/* ============================================================
   Heravia — Application JavaScript
   v2: Drawer, floating composer, filter sheet, Cmd+K, a11y
   ============================================================ */
(function () {
  'use strict';

  /* ═══════════════════════════════════════════════════════════
     THEME & GRAPHICS MODE
     ═══════════════════════════════════════════════════════════ */
  const THEME_KEY = 'heravia-theme';
  const GRAPHICS_KEY = 'heravia-graphics';
  const ENGINE_KEY = 'heravia-engine';

  function getPreferredTheme() {
    const stored = localStorage.getItem(THEME_KEY);
    return stored === 'light' || stored === 'dark' ? stored : 'dark';
  }

  let themeTransitionTimer = null;
  let themeSwitchSeq = 0;

  function applyTheme(theme) {
    document.documentElement.setAttribute('data-theme', theme);
    localStorage.setItem(THEME_KEY, theme);
    // Match icon with active mode: Moon when Dark, Sun when Light
    document.querySelectorAll('.icon-moon').forEach(el => el.style.display = theme === 'dark' ? '' : 'none');
    document.querySelectorAll('.icon-sun').forEach(el => el.style.display = theme === 'dark' ? 'none' : '');
    document.querySelectorAll('[data-action="toggle-theme"]').forEach(btn => {
      btn.setAttribute('aria-label', theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode');
    });
    const label = document.getElementById('themeStatus');
    if (label) label.textContent = theme === 'dark' ? 'Dark' : 'Light';
    const drawerLabel = document.getElementById('drawerThemeLabel');
    if (drawerLabel) drawerLabel.textContent = theme === 'dark' ? 'Dark' : 'Light';
    const metaTheme = document.getElementById('themeColorMeta');
    if (metaTheme) metaTheme.setAttribute('content', theme === 'light' ? '#F7F8FC' : '#0A0B0F');
  }

  function toggleTheme() {
    const root = document.documentElement;
    const current = root.getAttribute('data-theme') || 'dark';
    const next = current === 'dark' ? 'light' : 'dark';
    const isMinimal = root.getAttribute('data-graphics') === 'minimal';

    // In Minimal mode (zero backdrop-filter blur), native @property variable interpolation is 60fps;
    // in Glass mode, freeze child transitions during a single-pass View Transition crossfade.
    if (!isMinimal && typeof document.startViewTransition === 'function' && !prefersReducedMotion()) {
      const seq = ++themeSwitchSeq;
      root.classList.remove('h-theme-transition');
      root.classList.add('is-theme-switching');
      try {
        const transition = document.startViewTransition(() => {
          applyTheme(next);
        });
        if (transition && transition.finished && typeof transition.finished.finally === 'function') {
          transition.finished.finally(() => {
            if (seq === themeSwitchSeq) {
              root.classList.remove('is-theme-switching');
            }
          });
        } else {
          root.classList.remove('is-theme-switching');
        }
        return;
      } catch {
        root.classList.remove('is-theme-switching');
      }
    }

    root.classList.remove('is-theme-switching');
    root.classList.add('h-theme-transition');
    if (themeTransitionTimer) clearTimeout(themeTransitionTimer);
    themeTransitionTimer = setTimeout(() => {
      root.classList.remove('h-theme-transition');
      themeTransitionTimer = null;
    }, 360);

    applyTheme(next);
  }

  function applyGraphics(mode) {
    if (mode === 'minimal') {
      document.documentElement.setAttribute('data-graphics', 'minimal');
    } else {
      document.documentElement.removeAttribute('data-graphics');
    }
    localStorage.setItem(GRAPHICS_KEY, mode);
    const label = document.getElementById('graphicsStatus');
    if (label) label.textContent = mode === 'minimal' ? 'Minimal' : 'Glass';
  }

  function toggleGraphics() {
    const isMinimal = document.documentElement.getAttribute('data-graphics') === 'minimal';
    applyGraphics(isMinimal ? 'full' : 'minimal');
  }

  /* ═══════════════════════════════════════════════════════════
     NAVIGATION DRAWER
     ═══════════════════════════════════════════════════════════ */
  let lastFocusedBeforeDrawer = null;

  function openDrawer() {
    const app = document.querySelector('.h-app');
    const drawer = document.querySelector('.h-drawer');
    if (!app || !drawer) return;

    lastFocusedBeforeDrawer = document.activeElement;
    closeFilterSheet();
    closeSettingsPopover();

    app.classList.add('drawer-open');
    drawer.setAttribute('aria-hidden', 'false');
    document.querySelectorAll('[data-action="open-drawer"]').forEach(b => b.setAttribute('aria-expanded', 'true'));

    const searchInput = document.querySelector('.h-drawer__search-input');
    if (searchInput) setTimeout(() => searchInput.focus(), 100);
  }

  function closeDrawer() {
    const app = document.querySelector('.h-app');
    const drawer = document.querySelector('.h-drawer');
    if (!app || !drawer) return;

    app.classList.remove('drawer-open');
    drawer.setAttribute('aria-hidden', 'true');
    document.querySelectorAll('[data-action="open-drawer"]').forEach(b => b.setAttribute('aria-expanded', 'false'));

    if (lastFocusedBeforeDrawer && typeof lastFocusedBeforeDrawer.focus === 'function') {
      lastFocusedBeforeDrawer.focus();
      lastFocusedBeforeDrawer = null;
    }
  }

  function isDrawerOpen() {
    const app = document.querySelector('.h-app');
    return Boolean(app && app.classList.contains('drawer-open'));
  }

  function initDrawer() {
    document.querySelectorAll('[data-action="open-drawer"]').forEach(btn => {
      btn.addEventListener('click', openDrawer);
    });

    document.querySelectorAll('[data-action="close-drawer"]').forEach(btn => {
      btn.addEventListener('click', closeDrawer);
    });

    const backdrop = document.querySelector('.h-drawer-backdrop');
    if (backdrop) backdrop.addEventListener('click', closeDrawer);

    // Searchable discovery history
    const searchInput = document.querySelector('.h-drawer__search-input');
    if (searchInput) {
      searchInput.addEventListener('input', () => {
        const query = searchInput.value.trim().toLowerCase();
        document.querySelectorAll('.h-drawer__item[data-query]').forEach(item => {
          const text = (item.dataset.query || '').toLowerCase();
          item.style.display = text.includes(query) ? '' : 'none';
        });
      });
    }

    // Delegated click handler supports both SSR and streamed history entries
    const drawerBody = document.querySelector('.h-drawer__body');
    if (drawerBody) {
      drawerBody.addEventListener('click', (e) => {
        const item = e.target.closest('.h-drawer__item[data-query]');
        if (!item) return;
        const query = item.dataset.query;
        if (!query) return;
        const engineInput = document.getElementById('engineInput');
        const engine = engineInput ? engineInput.value : 'fast';
        closeDrawer();
        window.location.href = '/?q=' + encodeURIComponent(query) + '&engine=' + encodeURIComponent(engine);
      });
    }
  }

  /* ═══════════════════════════════════════════════════════════
     SSE DISCOVERY STREAMING & SAFE DOM RENDERING
     ═══════════════════════════════════════════════════════════ */
  const SVG_NS = 'http://www.w3.org/2000/svg';
  const FILTER_LABELS = {
    free: 'Free Only',
    opensource: 'Open Source',
    api: 'Has API',
  };

  let activeController = null;
  let activeRequestSeq = 0;
  let activePendingTurn = null;

  function isSafeHttpUrl(rawUrl) {
    if (typeof rawUrl !== 'string') return false;
    const trimmed = rawUrl.trim();
    if (!trimmed) return false;
    try {
      const parsed = new URL(trimmed);
      return parsed.protocol === 'http:' || parsed.protocol === 'https:';
    } catch {
      return false;
    }
  }

  function prefersReducedMotion() {
    return Boolean(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
  }

  const PROSE_INLINE_RE = /(\*\*[^*\n]+?\*\*|`[^`\n]+?`)/g;
  const PROSE_BULLET_RE = /^\s{0,3}[-*]\s+(.+)$/;
  const PROSE_HEADING_RE = /^\s{0,3}#{1,3}\s+(.+)$/;

  function appendFormattedInline(parentEl, text) {
    if (!parentEl || typeof text !== 'string' || !text) return;
    PROSE_INLINE_RE.lastIndex = 0;
    let lastIdx = 0;
    let match;
    while ((match = PROSE_INLINE_RE.exec(text)) !== null) {
      if (match.index > lastIdx) {
        parentEl.appendChild(document.createTextNode(text.slice(lastIdx, match.index)));
      }
      const token = match[0];
      if (token.length > 4 && token.startsWith('**') && token.endsWith('**')) {
        const strong = document.createElement('strong');
        strong.textContent = token.slice(2, -2);
        parentEl.appendChild(strong);
      } else if (token.length > 2 && token.startsWith('`') && token.endsWith('`')) {
        const code = document.createElement('code');
        code.className = 'h-prose__code';
        code.textContent = token.slice(1, -1);
        parentEl.appendChild(code);
      } else {
        parentEl.appendChild(document.createTextNode(token));
      }
      lastIdx = PROSE_INLINE_RE.lastIndex;
    }
    if (lastIdx < text.length) {
      parentEl.appendChild(document.createTextNode(text.slice(lastIdx)));
    }
  }

  function renderSafeProse(rawText) {
    const container = document.createElement('div');
    container.className = 'h-ai-response__text';
    const normalized = String(rawText || '').replace(/\r\n?/g, '\n');
    if (!normalized.trim()) return container;

    let paraLines = [];
    let listEl = null;

    function flushPara() {
      if (paraLines.length === 0) return;
      const p = document.createElement('p');
      p.className = 'h-prose__p';
      paraLines.forEach((ln, idx) => {
        if (idx > 0) p.appendChild(document.createElement('br'));
        appendFormattedInline(p, ln);
      });
      container.appendChild(p);
      paraLines = [];
    }

    function flushList() {
      if (listEl) {
        container.appendChild(listEl);
        listEl = null;
      }
    }

    normalized.split('\n').forEach(line => {
      const trimmed = line.trim();
      if (!trimmed) {
        flushPara();
        flushList();
        return;
      }
      const bulletMatch = PROSE_BULLET_RE.exec(line);
      if (bulletMatch) {
        flushPara();
        if (!listEl) {
          listEl = document.createElement('ul');
          listEl.className = 'h-prose__list';
        }
        const li = document.createElement('li');
        appendFormattedInline(li, bulletMatch[1].trim());
        listEl.appendChild(li);
        return;
      }
      const headingMatch = PROSE_HEADING_RE.exec(line);
      if (headingMatch) {
        flushPara();
        flushList();
        const headingP = document.createElement('p');
        headingP.className = 'h-prose__p h-prose__heading';
        appendFormattedInline(headingP, headingMatch[1].trim());
        container.appendChild(headingP);
        return;
      }
      flushList();
      paraLines.push(trimmed);
    });

    flushPara();
    flushList();
    return container;
  }

  function createSvgIcon(kind, size) {
    const svg = document.createElementNS(SVG_NS, 'svg');
    const dim = String(size || 16);
    svg.setAttribute('width', dim);
    svg.setAttribute('height', dim);
    svg.setAttribute('viewBox', '0 0 24 24');
    svg.setAttribute('fill', 'none');
    svg.setAttribute('stroke', 'currentColor');
    svg.setAttribute('stroke-width', '2');

    function add(tag, attrs) {
      const el = document.createElementNS(SVG_NS, tag);
      Object.keys(attrs).forEach(k => el.setAttribute(k, String(attrs[k])));
      svg.appendChild(el);
    }

    if (kind === 'search') {
      add('circle', { cx: 11, cy: 11, r: 8 });
      add('line', { x1: 21, y1: 21, x2: 16.65, y2: 16.65 });
    } else if (kind === 'empty') {
      svg.setAttribute('stroke-width', '1.5');
      add('circle', { cx: 11, cy: 11, r: 8 });
      add('line', { x1: 21, y1: 21, x2: 16.65, y2: 16.65 });
      add('line', { x1: 8, y1: 11, x2: 14, y2: 11 });
    } else if (kind === 'alert') {
      add('circle', { cx: 12, cy: 12, r: 10 });
      add('line', { x1: 12, y1: 8, x2: 12, y2: 12 });
      add('line', { x1: 12, y1: 16, x2: 12.01, y2: 16 });
    } else if (kind === 'bookmark') {
      add('path', { d: 'M19 21l-7-5-7 5V5a2 2 0 012-2h10a2 2 0 012 2z' });
    } else if (kind === 'external') {
      svg.setAttribute('stroke-linecap', 'round');
      add('path', { d: 'M18 13v6a2 2 0 01-2 2H5a2 2 0 01-2-2V8a2 2 0 012-2h6' });
      add('polyline', { points: '15 3 21 3 21 9' });
      add('line', { x1: 10, y1: 14, x2: 21, y2: 3 });
    } else if (kind === 'globe') {
      svg.setAttribute('stroke-width', '1.8');
      add('circle', { cx: 12, cy: 12, r: 10 });
      add('line', { x1: 2, y1: 12, x2: 22, y2: 12 });
      add('path', { d: 'M12 2a15.3 15.3 0 014 10 15.3 15.3 0 01-4 10 15.3 15.3 0 01-4-10 15.3 15.3 0 014-10z' });
    } else if (kind === 'compare') {
      svg.setAttribute('stroke-linecap', 'round');
      svg.setAttribute('stroke-linejoin', 'round');
      add('rect', { x: 3, y: 4, width: 7, height: 16, rx: '1.5' });
      add('rect', { x: 14, y: 4, width: 7, height: 16, rx: '1.5' });
    } else if (kind === 'folderPlus') {
      svg.setAttribute('stroke-linecap', 'round');
      svg.setAttribute('stroke-linejoin', 'round');
      add('path', { d: 'M22 19a2 2 0 01-2 2H4a2 2 0 01-2-2V5a2 2 0 012-2h5l2 3h9a2 2 0 012 2z' });
      add('line', { x1: 12, y1: 11, x2: 12, y2: 17 });
      add('line', { x1: 9, y1: 14, x2: 15, y2: 14 });
    } else if (kind === 'folder') {
      svg.setAttribute('stroke-linecap', 'round');
      svg.setAttribute('stroke-linejoin', 'round');
      add('path', { d: 'M22 19a2 2 0 01-2 2H4a2 2 0 01-2-2V5a2 2 0 012-2h5l2 3h9a2 2 0 012 2z' });
    } else if (kind === 'download') {
      svg.setAttribute('stroke-linecap', 'round');
      svg.setAttribute('stroke-linejoin', 'round');
      add('path', { d: 'M21 15v4a2 2 0 01-2 2H5a2 2 0 01-2-2v-4' });
      add('polyline', { points: '7 10 12 15 17 10' });
      add('line', { x1: 12, y1: 15, x2: 12, y2: 3 });
    } else if (kind === 'edit') {
      svg.setAttribute('stroke-linecap', 'round');
      svg.setAttribute('stroke-linejoin', 'round');
      add('path', { d: 'M11 4H4a2 2 0 00-2 2v14a2 2 0 002 2h14a2 2 0 002-2v-7' });
      add('path', { d: 'M18.5 2.5a2.121 2.121 0 013 3L12 15l-4 1 1-4 9.5-9.5z' });
    } else if (kind === 'trash') {
      svg.setAttribute('stroke-linecap', 'round');
      svg.setAttribute('stroke-linejoin', 'round');
      add('polyline', { points: '3 6 5 6 21 6' });
      add('path', { d: 'M19 6l-1 14a2 2 0 01-2 2H8a2 2 0 01-2-2L5 6' });
      add('path', { d: 'M10 11v6' });
      add('path', { d: 'M14 11v6' });
      add('path', { d: 'M9 6V4a1 1 0 011-1h4a1 1 0 011 1v2' });
    } else if (kind === 'check') {
      svg.setAttribute('stroke-linecap', 'round');
      svg.setAttribute('stroke-linejoin', 'round');
      add('polyline', { points: '20 6 9 17 4 12' });
    } else if (kind === 'close') {
      svg.setAttribute('stroke-linecap', 'round');
      add('line', { x1: 18, y1: 6, x2: 6, y2: 18 });
      add('line', { x1: 6, y1: 6, x2: 18, y2: 18 });
    }
    return svg;
  }

  function renderDrawerRecent(historyItems) {
    const container = document.getElementById('drawerRecent');
    const countEl = document.getElementById('recentCount');
    if (!container) return;

    const items = Array.isArray(historyItems) ? historyItems : [];
    if (countEl) countEl.textContent = items.length ? String(items.length) : '';
    container.textContent = '';

    if (items.length === 0) {
      const empty = document.createElement('div');
      empty.className = 'h-drawer__empty';
      empty.textContent = 'No recent searches';
      container.appendChild(empty);
      return;
    }

    items.forEach(entry => {
      if (!entry || typeof entry.query !== 'string' || !entry.query.trim()) return;
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'h-drawer__item' + (entry.active ? ' active' : '');
      btn.dataset.query = entry.query;
      btn.title = entry.query;
      btn.appendChild(createSvgIcon('search', 16));
      const label = document.createElement('span');
      label.textContent = entry.query;
      btn.appendChild(label);
      container.appendChild(btn);
    });

    const searchInput = document.querySelector('.h-drawer__search-input');
    if (searchInput && searchInput.value.trim()) {
      const filterText = searchInput.value.trim().toLowerCase();
      container.querySelectorAll('.h-drawer__item[data-query]').forEach(el => {
        const q = (el.dataset.query || '').toLowerCase();
        el.style.display = q.includes(filterText) ? '' : 'none';
      });
    }
  }

  const ALLOWED_ENGINES = ['fast', 'deep', 'research'];
  const ALLOWED_FILTERS = ['free', 'opensource', 'api'];
  const BROADEN_FILTER_ORDER = ['opensource', 'api', 'free'];
  const ALLOWED_CATEGORIES = ['Coding', 'Writing', 'Image & Video', 'Research', 'Productivity'];
  const CATEGORY_LOOKUP = ALLOWED_CATEGORIES.reduce((acc, cat) => {
    acc[cat.toLowerCase()] = cat;
    return acc;
  }, {});
  const recoveryMetadataMap = new WeakMap();
  let activeDiscoveryQuery = '';
  let activeSessionId = '';
  let hasSessionTurns = false;
  let cachedLandingNode = null;
  let setEngineController = null;

  function normalizeEngineValue(rawEngine, fallback) {
    if (typeof rawEngine === 'string') {
      const cleaned = rawEngine.trim().toLowerCase();
      if (ALLOWED_ENGINES.includes(cleaned)) return cleaned;
    }
    return ALLOWED_ENGINES.includes(fallback) ? fallback : 'fast';
  }

  function sanitizeQueryText(raw) {
    if (typeof raw !== 'string') return '';
    return raw.replace(/[\x00-\x1f\x7f]/g, ' ').trim().slice(0, 500);
  }

  function normalizeFilterList(rawFilters) {
    const items = Array.isArray(rawFilters)
      ? rawFilters
      : String(rawFilters || '').split(',');
    const valid = new Set();
    items.forEach(item => {
      if (typeof item !== 'string') return;
      const cleaned = item.trim().toLowerCase();
      if (ALLOWED_FILTERS.includes(cleaned)) {
        valid.add(cleaned);
      }
    });
    return ALLOWED_FILTERS.filter(f => valid.has(f));
  }

  function normalizeCategoryValue(rawCategory) {
    if (typeof rawCategory !== 'string') return '';
    const cleaned = rawCategory.trim().toLowerCase();
    return CATEGORY_LOOKUP[cleaned] || '';
  }

  function getInitialHydratedState() {
    const fallback = {
      q: '',
      engine: 'fast',
      explicitEngine: false,
      filters: [],
      category: '',
      hasHydratedResults: false,
    };
    const canvas = document.querySelector('.h-canvas');
    if (!canvas) return fallback;
    const raw = canvas.getAttribute('data-initial-state');
    if (!raw) return fallback;
    try {
      const parsed = JSON.parse(raw);
      if (!parsed || typeof parsed !== 'object') return fallback;
      const eng = normalizeEngineValue(parsed.engine, 'fast');
      return {
        sid: typeof parsed.sid === 'string' ? parsed.sid.trim() : '',
        q: sanitizeQueryText(parsed.q || ''),
        engine: eng,
        explicitEngine: Boolean(parsed.explicitEngine),
        filters: normalizeFilterList(parsed.filters),
        category: normalizeCategoryValue(parsed.category),
        hasHydratedResults: Boolean(parsed.hasHydratedResults),
      };
    } catch {
      return fallback;
    }
  }

  function parseUrlSearchState(searchStr) {
    const params = new URLSearchParams(searchStr || '');
    const allowedKeys = new Set(['q', 'engine', 'filters', 'category']);
    let hadMalformedParams = false;

    params.forEach((_val, key) => {
      if (!allowedKeys.has(key)) hadMalformedParams = true;
    });

    const rawQ = params.get('q');
    const q = sanitizeQueryText(rawQ || '');
    if (rawQ !== null && rawQ.trim() !== q) {
      hadMalformedParams = true;
    }
    if (rawQ !== null && !q) {
      hadMalformedParams = true;
    }

    const rawEngine = (params.get('engine') || '').trim().toLowerCase();
    const explicitEngine = ALLOWED_ENGINES.includes(rawEngine);
    if (params.has('engine') && !explicitEngine) {
      hadMalformedParams = true;
    }

    const rawFilterTokens = params.getAll('filters').join(',').split(',')
      .map(s => s.trim().toLowerCase())
      .filter(Boolean);
    const filters = normalizeFilterList(rawFilterTokens);
    if (rawFilterTokens.length !== filters.length || params.getAll('filters').length > 1) {
      hadMalformedParams = true;
    }

    const rawCategory = (params.get('category') || '').trim();
    const category = normalizeCategoryValue(rawCategory);
    if (params.has('category') && (!category || rawCategory !== category)) {
      hadMalformedParams = true;
    }

    return {
      q,
      engine: explicitEngine ? rawEngine : null,
      explicitEngine,
      filters,
      category,
      hadMalformedParams,
    };
  }

  function buildDiscoveryUrl(q, engine, filters, category) {
    const params = new URLSearchParams();
    const cleanQ = sanitizeQueryText(q || '');
    const normEngine = normalizeEngineValue(engine, 'fast');
    const normFilters = normalizeFilterList(filters);
    const normCategory = normalizeCategoryValue(category);

    if (cleanQ) {
      params.set('q', cleanQ);
    }
    if (cleanQ || normEngine === 'deep' || normEngine === 'research') {
      params.set('engine', normEngine);
    }
    if (normFilters.length > 0) {
      params.set('filters', normFilters.join(','));
    }
    if (normCategory) {
      params.set('category', normCategory);
    }

    const qs = params.toString();
    return qs ? `/?${qs}` : '/';
  }

  function currentUrlSnapshot(overrides) {
    const engineInput = document.getElementById('engineInput');
    const opts = overrides || {};
    const q = Object.prototype.hasOwnProperty.call(opts, 'q')
      ? sanitizeQueryText(opts.q || '')
      : activeDiscoveryQuery;
    const rawEngine = Object.prototype.hasOwnProperty.call(opts, 'engine')
      ? opts.engine
      : (engineInput ? engineInput.value : 'fast');
    const engine = normalizeEngineValue(rawEngine, 'fast');
    const filters = Object.prototype.hasOwnProperty.call(opts, 'filters')
      ? normalizeFilterList(opts.filters)
      : normalizeFilterList(Array.from(activeFilters));
    const category = Object.prototype.hasOwnProperty.call(opts, 'category')
      ? normalizeCategoryValue(opts.category)
      : normalizeCategoryValue(activeCategory);

    return { q, engine, filters, category };
  }

  function syncUrlState(mode, overrides) {
    if (!window.history || typeof window.history.replaceState !== 'function') return;
    const snapshot = currentUrlSnapshot(overrides);
    const targetUrl = buildDiscoveryUrl(
      snapshot.q,
      snapshot.engine,
      snapshot.filters,
      snapshot.category
    );
    const currentPathSearch = window.location.pathname + window.location.search;
    if (mode === 'push') {
      if (targetUrl !== currentPathSearch) {
        window.history.pushState(snapshot, '', targetUrl);
      } else {
        window.history.replaceState(snapshot, '', targetUrl);
      }
      return;
    }
    window.history.replaceState(snapshot, '', targetUrl);
  }

  function broadenRecoveryParams(payload) {
    if (!payload) return null;
    const cleanQ = sanitizeQueryText(payload.q || '');
    if (!cleanQ) return null;
    const normEngine = normalizeEngineValue(payload.engine, 'fast');
    const currentFilters = normalizeFilterList(payload.filters);
    const currentCategory = normalizeCategoryValue(payload.category);

    for (let i = 0; i < BROADEN_FILTER_ORDER.length; i++) {
      const targetFilter = BROADEN_FILTER_ORDER[i];
      if (currentFilters.includes(targetFilter)) {
        const remaining = currentFilters.filter(f => f !== targetFilter);
        return {
          q: cleanQ,
          engine: normEngine,
          filters: remaining,
          category: currentCategory,
          removed: targetFilter,
          action: 'filter',
          label: `Remove ${FILTER_LABELS[targetFilter] || targetFilter} filter and retry`,
        };
      }
    }

    if (currentCategory) {
      return {
        q: cleanQ,
        engine: normEngine,
        filters: [],
        category: '',
        removed: currentCategory,
        action: 'category',
        label: `Clear ${currentCategory} category and retry`,
      };
    }

    if (normEngine === 'fast') {
      return {
        q: cleanQ,
        engine: 'deep',
        filters: [],
        category: '',
        removed: 'fast',
        action: 'engine',
        label: 'Switch to Deep Discovery and retry',
      };
    }

    return null;
  }

  function createRecoveryControlsNode(recoveryPayload) {
    if (!recoveryPayload || !sanitizeQueryText(recoveryPayload.q || '')) return null;
    const wrap = document.createElement('div');
    wrap.className = 'h-recovery';

    const retryBtn = document.createElement('button');
    retryBtn.type = 'button';
    retryBtn.className = 'h-recovery__btn h-recovery__btn--retry';
    retryBtn.setAttribute('aria-label', 'Retry the exact query');
    retryBtn.textContent = 'Retry';
    wrap.appendChild(retryBtn);

    const broadenPlan = broadenRecoveryParams(recoveryPayload);
    if (broadenPlan) {
      const broadenBtn = document.createElement('button');
      broadenBtn.type = 'button';
      broadenBtn.className = 'h-recovery__btn h-recovery__btn--broaden';
      broadenBtn.setAttribute('aria-label', broadenPlan.label);
      broadenBtn.textContent = 'Broaden filters';
      wrap.appendChild(broadenBtn);
    }

    return wrap;
  }

  function attachRecoveryMetadata(node, recoveryPayload) {
    if (!node || !recoveryPayload || !sanitizeQueryText(recoveryPayload.q || '')) return;
    recoveryMetadataMap.set(node, {
      q: sanitizeQueryText(recoveryPayload.q),
      engine: normalizeEngineValue(recoveryPayload.engine, 'fast'),
      filters: normalizeFilterList(recoveryPayload.filters),
      category: normalizeCategoryValue(recoveryPayload.category),
    });
  }

  function getRecoveryMetadata(node) {
    if (!node) return null;
    if (recoveryMetadataMap.has(node)) {
      return recoveryMetadataMap.get(node);
    }
    const raw = node.getAttribute('data-recovery');
    if (!raw) return null;
    try {
      const parsed = JSON.parse(raw);
      if (!parsed || typeof parsed !== 'object') return null;
      const normalized = {
        q: sanitizeQueryText(parsed.q || ''),
        engine: normalizeEngineValue(parsed.engine, 'fast'),
        filters: normalizeFilterList(parsed.filters),
        category: normalizeCategoryValue(parsed.category),
      };
      if (!normalized.q) return null;
      recoveryMetadataMap.set(node, normalized);
      return normalized;
    } catch {
      return null;
    }
  }

  function createEmptyStateNode(recoveryPayload) {
    const empty = document.createElement('div');
    empty.className = 'h-empty';
    const icon = document.createElement('div');
    icon.className = 'h-empty__icon';
    icon.setAttribute('aria-hidden', 'true');
    icon.appendChild(createSvgIcon('empty', 32));
    const text = document.createElement('p');
    text.className = 'h-empty__text';
    text.textContent = 'No results found. Try rephrasing your query, adjusting active filters, or using different keywords.';
    empty.appendChild(icon);
    empty.appendChild(text);

    const recoveryControls = createRecoveryControlsNode(recoveryPayload);
    if (recoveryControls) {
      empty.appendChild(recoveryControls);
      attachRecoveryMetadata(empty, recoveryPayload);
    }
    return empty;
  }

  function createErrorBannerNode(message, recoveryPayload) {
    const banner = document.createElement('div');
    banner.className = 'h-error-banner';
    banner.setAttribute('role', 'alert');
    const main = document.createElement('div');
    main.className = 'h-error-banner__main';
    main.appendChild(createSvgIcon('alert', 16));
    const span = document.createElement('span');
    span.textContent = message || 'Something went wrong while processing your query. Please try again.';
    main.appendChild(span);
    banner.appendChild(main);

    const recoveryControls = createRecoveryControlsNode(recoveryPayload);
    if (recoveryControls) {
      banner.appendChild(recoveryControls);
      attachRecoveryMetadata(banner, recoveryPayload);
    }
    return banner;
  }

  function createSkeletonCardsGrid(count) {
    const grid = document.createElement('div');
    grid.className = 'h-cards h-cards--grid';
    grid.setAttribute('aria-hidden', 'true');

    for (let i = 0; i < count; i++) {
      const card = document.createElement('div');
      card.className = 'h-card h-card--skeleton';

      const head = document.createElement('div');
      head.className = 'h-card--skeleton__header';
      const icon = document.createElement('div');
      icon.className = 'h-skeleton h-card--skeleton__icon';
      const meta = document.createElement('div');
      meta.className = 'h-card--skeleton__meta';
      const titleLine = document.createElement('div');
      titleLine.className = 'h-skeleton h-card--skeleton__line h-card--skeleton__line--title';
      const subLine = document.createElement('div');
      subLine.className = 'h-skeleton h-card--skeleton__line h-card--skeleton__line--sub';
      meta.appendChild(titleLine);
      meta.appendChild(subLine);
      head.appendChild(icon);
      head.appendChild(meta);

      const body1 = document.createElement('div');
      body1.className = 'h-skeleton h-card--skeleton__line h-card--skeleton__line--body';
      const body2 = document.createElement('div');
      body2.className = 'h-skeleton h-card--skeleton__line h-card--skeleton__line--short';

      const tags = document.createElement('div');
      tags.className = 'h-card--skeleton__tags';
      const tag1 = document.createElement('div');
      tag1.className = 'h-skeleton h-card--skeleton__tag';
      const tag2 = document.createElement('div');
      tag2.className = 'h-skeleton h-card--skeleton__tag';
      tags.appendChild(tag1);
      tags.appendChild(tag2);

      card.appendChild(head);
      card.appendChild(body1);
      card.appendChild(body2);
      card.appendChild(tags);
      grid.appendChild(card);
    }
    return grid;
  }

  function createStageIndicator(engine) {
    const wrap = document.createElement('div');
    wrap.className = 'h-stage';
    wrap.setAttribute('role', 'status');
    wrap.setAttribute('aria-live', 'polite');

    const top = document.createElement('div');
    top.className = 'h-stage__top';

    const status = document.createElement('div');
    status.className = 'h-stage__status';
    const pulse = document.createElement('span');
    pulse.className = 'h-stage__pulse';
    pulse.setAttribute('aria-hidden', 'true');
    const label = document.createElement('span');
    label.textContent = engine === 'research' ? 'Querying ChromaDB & Neo4j graph…' : 'Searching web…';
    status.appendChild(pulse);
    status.appendChild(label);

    const timer = document.createElement('span');
    timer.className = 'h-stage__timer tabular-nums';
    timer.textContent = '0.0s';

    top.appendChild(status);
    top.appendChild(timer);
    wrap.appendChild(top);

    const stepsBar = document.createElement('div');
    stepsBar.className = 'h-stage__steps';
    let stepDefs;
    if (engine === 'fast') {
      stepDefs = [
        { key: 'searching', text: 'Search web' },
        { key: 'drafting', text: 'Draft response' },
      ];
    } else if (engine === 'research') {
      stepDefs = [
        { key: 'searching', text: 'ChromaDB + Neo4j' },
        { key: 'fusing', text: 'Drift RRF rank' },
      ];
    } else {
      stepDefs = [
        { key: 'searching', text: 'Search web' },
        { key: 'drafting', text: 'Draft models' },
        { key: 'fusing', text: 'Fuse results' },
      ];
    }

    const stepNodes = {};
    stepDefs.forEach(def => {
      const pill = document.createElement('span');
      pill.className = 'h-stage__step';
      pill.textContent = def.text;
      stepsBar.appendChild(pill);
      stepNodes[def.key] = pill;
    });
    wrap.appendChild(stepsBar);

    const order = stepDefs.map(d => d.key);

    function setStage(stageKey, info) {
      const activeIdx = order.indexOf(stageKey);
      order.forEach((key, idx) => {
        const node = stepNodes[key];
        if (!node) return;
        node.classList.toggle('is-done', activeIdx > idx);
        node.classList.toggle('is-active', activeIdx === idx);
      });

      if (stageKey === 'searching') {
        if (info && info.rewritten && typeof info.effective_query === 'string' && info.effective_query.trim()) {
          label.textContent = 'Searching: ' + info.effective_query.trim();
        } else if (info && typeof info.message === 'string' && info.message.trim()) {
          label.textContent = info.message;
        } else {
          label.textContent = 'Searching web…';
        }
      } else if (info && typeof info.message === 'string' && info.message.trim()) {
        label.textContent = info.message;
      } else if (stageKey === 'drafting') {
        if (engine === 'fast') {
          label.textContent = 'Drafting response…';
        } else if (info && typeof info.completed === 'number' && typeof info.total === 'number') {
          label.textContent = `Drafting with models (${info.completed}/${info.total})…`;
        } else {
          label.textContent = 'Drafting with models…';
        }
      } else if (stageKey === 'fusing') {
        label.textContent = 'Fusing results…';
      }

      if (info && typeof info.elapsed_ms === 'number') {
        timer.textContent = (info.elapsed_ms / 1000).toFixed(1) + 's';
      }
    }

    setStage('searching', { elapsed_ms: 0 });
    return { element: wrap, setStage };
  }

  /* ═══════════════════════════════════════════════════════════
     COMPARISON STRIP & CARD METADATA REGISTRY
     ═══════════════════════════════════════════════════════════ */
  const MAX_COMPARE_TOOLS = 3;
  const COMPARE_TRACKING_PARAMS = new Set(['ref', 'fbclid', 'gclid']);
  const PRICING_DISPLAY_LABELS = {
    free: 'Free',
    freemium: 'Freemium',
    paid: 'Paid',
    'open-source': 'Open Source',
  };
  const cardMetadataMap = new WeakMap();
  let compareSelected = [];
  let compareDrawerExpanded = false;
  let lastCompareTrigger = null;

  function normalizeCompareUrl(rawUrl) {
    if (!isSafeHttpUrl(rawUrl)) return '';
    try {
      const parsed = new URL(rawUrl.trim());
      const scheme = parsed.protocol.toLowerCase();
      let host = parsed.hostname.toLowerCase();
      if (host.startsWith('www.')) host = host.slice(4);
      const port = parsed.port ? ':' + parsed.port : '';
      const path = parsed.pathname.replace(/\/+$/, '');
      const kept = [];
      parsed.searchParams.forEach((v, k) => {
        const lk = k.toLowerCase();
        if (!lk.startsWith('utm_') && !COMPARE_TRACKING_PARAMS.has(lk)) {
          kept.push([k, v]);
        }
      });
      kept.sort((a, b) => a[0].localeCompare(b[0]) || a[1].localeCompare(b[1]));
      const qs = kept.length ? '?' + new URLSearchParams(kept).toString() : '';
      return scheme + '//' + host + port + path + qs;
    } catch {
      return '';
    }
  }

  function normalizeCompareTool(item) {
    const raw = item && typeof item === 'object' ? item : {};
    const name = String(raw.name || raw.title || 'Untitled Tool').trim() || 'Untitled Tool';
    const url = isSafeHttpUrl(raw.url) ? raw.url.trim() : '';
    const normUrl = normalizeCompareUrl(url);
    const compareKey = normUrl || ('name:' + name.toLowerCase().replace(/\s+/g, ' ').trim());
    const pmRaw = typeof raw.pricing_model === 'string' ? raw.pricing_model.trim().toLowerCase() : 'unknown';

    const out = {
      compareKey,
      name,
      url,
      domain: String(raw.domain || '').trim(),
      pricing_model: PRICING_DISPLAY_LABELS[pmRaw] ? pmRaw : 'unknown',
      pricing: String(raw.pricing || '').trim(),
      open_source: typeof raw.open_source === 'boolean' ? raw.open_source : null,
      has_api: typeof raw.has_api === 'boolean' ? raw.has_api : null,
      best_for: String(raw.best_for || '').trim(),
      pros: Array.isArray(raw.pros) ? raw.pros.filter(p => typeof p === 'string' && p.trim()).slice(0, 3) : [],
      cons: Array.isArray(raw.cons) ? raw.cons.filter(c => typeof c === 'string' && c.trim()).slice(0, 3) : [],
      tagline: String(raw.tagline || '').trim(),
    };
    if (raw.research_meta && typeof raw.research_meta === 'object') {
      out.research_meta = {
        tool_id: String(raw.research_meta.tool_id || '').trim(),
        drift_score: Number(raw.research_meta.drift_score || 0),
        health_status: String(raw.research_meta.health_status || 'ACTIVE').toUpperCase(),
        license: String(raw.research_meta.license || '').trim(),
        developer: String(raw.research_meta.developer || '').trim(),
      };
    }
    return out;
  }

  function getCardCompareMetadata(card) {
    if (!card) return null;
    if (cardMetadataMap.has(card)) return cardMetadataMap.get(card);
    const rawJson = card.dataset ? card.dataset.compare : '';
    if (!rawJson) return null;
    try {
      const parsed = JSON.parse(rawJson);
      const normalized = normalizeCompareTool(parsed);
      cardMetadataMap.set(card, normalized);
      return normalized;
    } catch {
      return null;
    }
  }

  function announceCompareStatus(message) {
    const statusEl = document.getElementById('compareLiveStatus');
    if (statusEl) {
      statusEl.textContent = message || '';
    }
  }

  function isCompareStripOpen() {
    const strip = document.getElementById('compareStrip');
    return Boolean(strip && !strip.hidden);
  }

  function positionCompareRoot() {
    const root = document.getElementById('compareRoot');
    const strip = document.getElementById('compareStrip');
    const composer = document.querySelector('.h-composer');
    if (!root || root.hidden || !composer) return;
    const composerRect = composer.getBoundingClientRect();
    const bottomPx = Math.max(88, Math.round(window.innerHeight - composerRect.top + 12));
    root.style.bottom = bottomPx + 'px';
    if (strip && !strip.hidden) {
      const maxH = Math.max(180, Math.round(composerRect.top - 84));
      strip.style.maxHeight = maxH + 'px';
    }
  }

  function formatComparePricing(tool) {
    if (tool.pricing_model && tool.pricing_model !== 'unknown' && PRICING_DISPLAY_LABELS[tool.pricing_model]) {
      return PRICING_DISPLAY_LABELS[tool.pricing_model];
    }
    return tool.pricing || 'Unknown';
  }

  function formatCompareTriState(value) {
    if (value === true) return 'Yes';
    if (value === false) return 'No';
    return 'Unknown';
  }

  function syncCompareCardsUI() {
    const selectedKeys = new Set(compareSelected.map(t => t.compareKey));
    const atLimit = compareSelected.length >= MAX_COMPARE_TOOLS;

    document.querySelectorAll('.h-card').forEach(card => {
      const btn = card.querySelector('.h-card__compare');
      if (!btn) return;
      const meta = getCardCompareMetadata(card);
      const isSelected = Boolean(meta && selectedKeys.has(meta.compareKey));
      const toolName = (meta && meta.name) || 'tool';

      btn.classList.toggle('is-compared', isSelected);
      btn.setAttribute('aria-pressed', isSelected ? 'true' : 'false');

      if (atLimit && !isSelected) {
        btn.disabled = true;
        btn.setAttribute('aria-disabled', 'true');
        btn.title = 'Compare limit reached (3 tools max). Deselect a tool to add another.';
        btn.setAttribute('data-tooltip', 'Limit 3 tools');
        btn.setAttribute('aria-label', 'Compare ' + toolName + ' (3-tool limit reached)');
      } else {
        btn.disabled = false;
        btn.setAttribute('aria-disabled', 'false');
        btn.removeAttribute('title');
        btn.setAttribute('data-tooltip', isSelected ? 'Comparing' : 'Compare');
        btn.setAttribute('aria-label', (isSelected ? 'Remove ' : 'Compare ') + toolName + (isSelected ? ' from comparison' : ''));
      }
    });
  }

  function buildCompareGrid() {
    const grid = document.getElementById('compareGrid');
    if (!grid) return;
    grid.textContent = '';
    grid.style.setProperty('--compare-cols', String(compareSelected.length));

    function makeRow() {
      const row = document.createElement('div');
      row.className = 'h-compare-row';
      row.setAttribute('role', 'row');
      return row;
    }

    function makeLabelCell(text, isCorner) {
      const cell = document.createElement('div');
      cell.className = 'h-compare-cell h-compare-cell--label';
      cell.setAttribute('role', isCorner ? 'columnheader' : 'rowheader');
      cell.textContent = text;
      return cell;
    }

    // Header row with tool title + domain + individual remove button
    const headerRow = makeRow();
    headerRow.appendChild(makeLabelCell('Tool', true));
    compareSelected.forEach(tool => {
      const cell = document.createElement('div');
      cell.className = 'h-compare-cell h-compare-cell--header';
      cell.setAttribute('role', 'columnheader');

      const meta = document.createElement('div');
      meta.className = 'h-compare-tool__meta';
      if (isSafeHttpUrl(tool.url)) {
        const link = document.createElement('a');
        link.className = 'h-compare-tool__name';
        link.href = tool.url;
        link.target = '_blank';
        link.rel = 'noopener noreferrer';
        link.textContent = tool.name;
        meta.appendChild(link);
      } else {
        const span = document.createElement('span');
        span.className = 'h-compare-tool__name';
        span.textContent = tool.name;
        meta.appendChild(span);
      }
      if (tool.domain) {
        const dom = document.createElement('div');
        dom.className = 'h-compare-tool__domain';
        dom.textContent = tool.domain;
        meta.appendChild(dom);
      }

      const removeBtn = document.createElement('button');
      removeBtn.type = 'button';
      removeBtn.className = 'h-compare-tool__remove';
      removeBtn.setAttribute('aria-label', 'Remove ' + tool.name + ' from comparison');
      removeBtn.appendChild(createSvgIcon('close', 13));
      removeBtn.addEventListener('click', () => removeCompareTool(tool.compareKey));

      cell.appendChild(meta);
      cell.appendChild(removeBtn);
      headerRow.appendChild(cell);
    });
    grid.appendChild(headerRow);

    // Pricing row
    const pricingRow = makeRow();
    pricingRow.appendChild(makeLabelCell('Pricing', false));
    compareSelected.forEach(tool => {
      const cell = document.createElement('div');
      cell.className = 'h-compare-cell';
      cell.setAttribute('role', 'cell');
      const badge = document.createElement('span');
      badge.className = 'h-compare-badge';
      badge.textContent = formatComparePricing(tool);
      cell.appendChild(badge);
      pricingRow.appendChild(cell);
    });
    grid.appendChild(pricingRow);

    // Open-Source row
    const osRow = makeRow();
    osRow.appendChild(makeLabelCell('Open-Source', false));
    compareSelected.forEach(tool => {
      const cell = document.createElement('div');
      cell.className = 'h-compare-cell';
      cell.setAttribute('role', 'cell');
      const badge = document.createElement('span');
      const label = formatCompareTriState(tool.open_source);
      badge.className = 'h-compare-badge' + (tool.open_source === true ? ' h-compare-badge--yes' : (tool.open_source === false ? ' h-compare-badge--no' : ''));
      badge.textContent = label;
      cell.appendChild(badge);
      osRow.appendChild(cell);
    });
    grid.appendChild(osRow);

    // API Availability row
    const apiRow = makeRow();
    apiRow.appendChild(makeLabelCell('API', false));
    compareSelected.forEach(tool => {
      const cell = document.createElement('div');
      cell.className = 'h-compare-cell';
      cell.setAttribute('role', 'cell');
      const badge = document.createElement('span');
      const label = formatCompareTriState(tool.has_api);
      badge.className = 'h-compare-badge' + (tool.has_api === true ? ' h-compare-badge--yes' : (tool.has_api === false ? ' h-compare-badge--no' : ''));
      badge.textContent = label;
      cell.appendChild(badge);
      apiRow.appendChild(cell);
    });
    grid.appendChild(apiRow);

    // Best For row
    const bestRow = makeRow();
    bestRow.appendChild(makeLabelCell('Best For', false));
    compareSelected.forEach(tool => {
      const cell = document.createElement('div');
      cell.className = 'h-compare-cell';
      cell.setAttribute('role', 'cell');
      cell.textContent = tool.best_for || tool.tagline || '—';
      bestRow.appendChild(cell);
    });
    grid.appendChild(bestRow);

    // Pros / Cons row
    const evalRow = makeRow();
    evalRow.appendChild(makeLabelCell('Pros / Cons', false));
    compareSelected.forEach(tool => {
      const cell = document.createElement('div');
      cell.className = 'h-compare-cell';
      cell.setAttribute('role', 'cell');
      const hasPros = tool.pros.length > 0;
      const hasCons = tool.cons.length > 0;
      if (hasPros || hasCons) {
        const list = document.createElement('ul');
        list.className = 'h-compare-bullets';
        tool.pros.forEach(pro => {
          const li = document.createElement('li');
          const m = document.createElement('span');
          m.className = 'h-compare-bullets__pro';
          m.setAttribute('aria-hidden', 'true');
          m.textContent = '+';
          const t = document.createElement('span');
          t.textContent = pro;
          li.appendChild(m);
          li.appendChild(t);
          list.appendChild(li);
        });
        tool.cons.forEach(con => {
          const li = document.createElement('li');
          const m = document.createElement('span');
          m.className = 'h-compare-bullets__con';
          m.setAttribute('aria-hidden', 'true');
          m.textContent = '−';
          const t = document.createElement('span');
          t.textContent = con;
          li.appendChild(m);
          li.appendChild(t);
          list.appendChild(li);
        });
        cell.appendChild(list);
      } else {
        cell.textContent = tool.tagline || '—';
      }
      evalRow.appendChild(cell);
    });
    grid.appendChild(evalRow);

    if (compareSelected.some(t => Boolean(t.research_meta))) {
      const driftRow = makeRow();
      driftRow.appendChild(makeLabelCell('Graph Health', false));
      compareSelected.forEach(tool => {
        const cell = document.createElement('div');
        cell.className = 'h-compare-cell';
        cell.setAttribute('role', 'cell');
        if (tool.research_meta) {
          const hs = String(tool.research_meta.health_status || 'ACTIVE').toUpperCase();
          const badge = document.createElement('span');
          badge.className = 'h-drift-badge h-drift-badge--' + hs.toLowerCase() + ' tabular-nums';
          badge.textContent = `${hs} · Drift ${Number(tool.research_meta.drift_score || 0).toFixed(2)}`;
          cell.appendChild(badge);
        } else {
          cell.textContent = '—';
        }
        driftRow.appendChild(cell);
      });
      grid.appendChild(driftRow);
    }
  }

  function renderCompareUI() {
    const root = document.getElementById('compareRoot');
    const bar = document.getElementById('compareBar');
    const barText = document.getElementById('compareBarText');
    const openBtn = document.getElementById('compareOpenBtn');
    const strip = document.getElementById('compareStrip');
    const countBadge = document.getElementById('compareCountBadge');
    if (!root || !bar || !strip) return;

    if (compareSelected.length === 0) {
      compareDrawerExpanded = false;
      root.hidden = true;
      bar.hidden = true;
      strip.hidden = true;
      strip.setAttribute('aria-hidden', 'true');
      return;
    }

    root.hidden = false;
    if (compareSelected.length === 1 || !compareDrawerExpanded) {
      strip.hidden = true;
      strip.setAttribute('aria-hidden', 'true');
      bar.hidden = false;
      if (compareSelected.length === 1) {
        if (barText) barText.textContent = '1 tool selected — select 1–2 more to compare';
        if (openBtn) openBtn.hidden = true;
      } else {
        if (barText) barText.textContent = compareSelected.length + ' tools selected';
        if (openBtn) {
          openBtn.hidden = false;
          openBtn.textContent = 'Open comparison';
        }
      }
    } else {
      bar.hidden = true;
      strip.hidden = false;
      strip.setAttribute('aria-hidden', 'false');
      if (countBadge) countBadge.textContent = compareSelected.length + ' of ' + MAX_COMPARE_TOOLS;
      buildCompareGrid();
    }

    positionCompareRoot();
  }

  function openCompareStrip() {
    if (compareSelected.length < 2) return;
    compareDrawerExpanded = true;
    renderCompareUI();
    announceCompareStatus('Comparison opened for ' + compareSelected.length + ' tools.');
  }

  function closeCompareStrip(restoreFocus) {
    if (!isCompareStripOpen()) return;
    compareDrawerExpanded = false;
    renderCompareUI();
    announceCompareStatus('Comparison collapsed. ' + compareSelected.length + ' tools remain selected.');
    if (restoreFocus) {
      if (lastCompareTrigger && document.contains(lastCompareTrigger) && typeof lastCompareTrigger.focus === 'function') {
        lastCompareTrigger.focus();
      } else {
        const openBtn = document.getElementById('compareOpenBtn');
        if (openBtn && !openBtn.hidden) openBtn.focus();
      }
    }
  }

  function clearCompareSelection(restoreFocus) {
    compareSelected = [];
    compareDrawerExpanded = false;
    syncCompareCardsUI();
    renderCompareUI();
    announceCompareStatus('Comparison cleared.');
    if (restoreFocus) {
      if (lastCompareTrigger && document.contains(lastCompareTrigger) && typeof lastCompareTrigger.focus === 'function') {
        lastCompareTrigger.focus();
      } else {
        const composerInput = document.getElementById('composerInput');
        if (composerInput) composerInput.focus();
      }
    }
  }

  function removeCompareTool(compareKey) {
    const idx = compareSelected.findIndex(t => t.compareKey === compareKey);
    if (idx === -1) return;
    const removed = compareSelected[idx];
    compareSelected.splice(idx, 1);
    if (compareSelected.length < 2) {
      compareDrawerExpanded = false;
    }
    syncCompareCardsUI();
    renderCompareUI();
    announceCompareStatus('Removed ' + removed.name + ' from comparison.');
  }

  function toggleCardCompare(btn) {
    const card = btn.closest('.h-card');
    if (!card) return;
    const tool = getCardCompareMetadata(card);
    if (!tool) return;
    lastCompareTrigger = btn;

    const existingIdx = compareSelected.findIndex(t => t.compareKey === tool.compareKey);
    if (existingIdx !== -1) {
      compareSelected.splice(existingIdx, 1);
      if (compareSelected.length < 2) {
        compareDrawerExpanded = false;
      }
      syncCompareCardsUI();
      renderCompareUI();
      announceCompareStatus('Removed ' + tool.name + ' from comparison.');
      return;
    }

    if (compareSelected.length >= MAX_COMPARE_TOOLS) {
      syncCompareCardsUI();
      announceCompareStatus('Compare limit reached (3 tools max). Deselect a tool to add another.');
      return;
    }

    compareSelected.push(tool);
    if (compareSelected.length >= 2) {
      compareDrawerExpanded = true;
    }
    syncCompareCardsUI();
    renderCompareUI();
    announceCompareStatus('Added ' + tool.name + ' to comparison. ' + compareSelected.length + ' of ' + MAX_COMPARE_TOOLS + ' selected.');
  }

  function createFollowupsBar(followups) {
    const wrap = document.createElement('div');
    wrap.className = 'h-followups';
    wrap.setAttribute('role', 'group');
    wrap.setAttribute('aria-label', 'Suggested follow-ups');
    followups.forEach(fq => {
      if (typeof fq !== 'string' || !fq.trim()) return;
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'h-followup-pill';
      btn.dataset.followup = fq.trim();
      btn.textContent = fq.trim();
      wrap.appendChild(btn);
    });
    return wrap;
  }

  /* ═══════════════════════════════════════════════════════════
     RESEARCH TELEMETRY & PILLAR 3 COUNTERFACTUAL DETOUR DIALOG
     ═══════════════════════════════════════════════════════════ */
  let detourState = {
    open: false,
    toolId: '',
    toolName: '',
    openSourceOnly: false,
    triggerEl: null,
    reqSeq: 0,
  };

  function createResearchTelemetryNode(telemetry) {
    if (!telemetry || typeof telemetry !== 'object') return null;
    const bar = document.createElement('div');
    bar.className = 'h-research-telemetry';
    bar.setAttribute('role', 'region');
    bar.setAttribute('aria-label', 'Graph-RAG quality telemetry');

    const metricsWrap = document.createElement('div');
    metricsWrap.className = 'h-research-telemetry__metrics';

    const zrrPct = Number(telemetry.zrr || 0) * 100;
    const ossPct = Math.round(Number(telemetry.oss_ratio || 0) * 100);
    const entropy = Number(telemetry.dev_entropy || 0);

    function addMetric(labelText, valText, toneClass) {
      const item = document.createElement('span');
      item.className = 'h-research-telemetry__item tabular-nums';
      const lbl = document.createElement('span');
      lbl.className = 'h-research-telemetry__label';
      lbl.textContent = labelText;
      const val = document.createElement('span');
      val.className = 'h-research-telemetry__val' + (toneClass ? ' ' + toneClass : '');
      val.textContent = valText;
      item.appendChild(lbl);
      item.appendChild(val);
      metricsWrap.appendChild(item);
    }

    const zrrTone = zrrPct === 0 ? 'is-good' : (zrrPct < 25 ? 'is-warn' : 'is-danger');
    addMetric('ZRR', zrrPct.toFixed(1) + '%', zrrTone);
    addMetric('OSS Ratio', ossPct + '%', '');
    addMetric('Dev Entropy', entropy.toFixed(2) + ' bits', '');

    const refreshBtn = document.createElement('button');
    refreshBtn.type = 'button';
    refreshBtn.className = 'h-research-telemetry__refresh';
    refreshBtn.setAttribute('aria-label', 'Refresh Neo4j graph metadata');
    refreshBtn.textContent = 'Refresh Graph';

    bar.appendChild(metricsWrap);
    bar.appendChild(refreshBtn);
    return bar;
  }

  async function handleRefreshResearchGraph(btn) {
    if (!btn || btn.disabled) return;
    btn.disabled = true;
    btn.textContent = 'Refreshing…';
    try {
      const res = await fetch('/api/research/refresh', { method: 'POST' });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        btn.textContent = 'Refresh failed';
      } else {
        const count = typeof data.tool_count === 'number' ? data.tool_count : '';
        btn.textContent = count ? `Refreshed (${count})` : 'Refreshed';
      }
    } catch {
      btn.textContent = 'Refresh failed';
    } finally {
      setTimeout(() => {
        btn.disabled = false;
        btn.textContent = 'Refresh Graph';
      }, 1800);
    }
  }

  function closeDetourModal(restoreFocus) {
    const modal = document.getElementById('detourModal');
    const backdrop = document.getElementById('detourBackdrop');
    if (modal) {
      modal.classList.remove('open');
      modal.setAttribute('aria-hidden', 'true');
      modal.hidden = true;
    }
    if (backdrop) {
      backdrop.classList.remove('open');
      backdrop.hidden = true;
    }
    const prevTrigger = detourState.triggerEl;
    detourState.open = false;
    detourState.triggerEl = null;
    if (restoreFocus && prevTrigger && document.contains(prevTrigger)) {
      prevTrigger.focus();
    }
  }

  function renderDetourLoading(bodyEl) {
    bodyEl.textContent = '';
    for (let i = 0; i < 2; i++) {
      const skel = document.createElement('div');
      skel.className = 'h-detour-skel';
      const l1 = document.createElement('div');
      l1.className = 'h-skeleton h-detour-skel__title';
      const l2 = document.createElement('div');
      l2.className = 'h-skeleton h-detour-skel__line';
      skel.appendChild(l1);
      skel.appendChild(l2);
      bodyEl.appendChild(skel);
    }
  }

  function renderDetourResults(bodyEl, payload) {
    bodyEl.textContent = '';
    const detours = Array.isArray(payload && payload.detours) ? payload.detours : [];
    const metaEl = document.getElementById('detourMetaText');
    if (metaEl) {
      const ms = payload && typeof payload.latency_ms === 'number' ? `${payload.latency_ms}ms` : '';
      metaEl.textContent = detours.length
        ? `${detours.length} active detour${detours.length === 1 ? '' : 's'}${ms ? ' · ' + ms : ''}`
        : (ms || '');
    }

    if (detours.length === 0) {
      const empty = document.createElement('div');
      empty.className = 'h-detour-empty';
      empty.textContent = detourState.openSourceOnly
        ? 'No active open-source detours found in the graph. Try turning off Open-Source Only.'
        : 'No active counterfactual detours found for this tool in Neo4j.';
      bodyEl.appendChild(empty);
      return;
    }

    const list = document.createElement('div');
    list.className = 'h-detour-list';

    detours.forEach(d => {
      const card = document.createElement('div');
      card.className = 'h-detour-item';

      const top = document.createElement('div');
      top.className = 'h-detour-item__top';

      const nameWrap = document.createElement('div');
      nameWrap.className = 'h-detour-item__title';
      if (isSafeHttpUrl(d.url)) {
        const link = document.createElement('a');
        link.href = d.url;
        link.target = '_blank';
        link.rel = 'noopener noreferrer';
        link.className = 'h-detour-item__link';
        link.textContent = d.name || 'Alternative Tool';
        nameWrap.appendChild(link);
      } else {
        const span = document.createElement('span');
        span.textContent = d.name || 'Alternative Tool';
        nameWrap.appendChild(span);
      }

      const hs = String(d.health_status || 'ACTIVE').toUpperCase();
      const badge = document.createElement('span');
      badge.className = 'h-drift-badge h-drift-badge--' + hs.toLowerCase() + ' tabular-nums';
      badge.textContent = `${hs} · Drift ${Number(d.drift_score || 0).toFixed(2)}`;

      top.appendChild(nameWrap);
      top.appendChild(badge);
      card.appendChild(top);

      const metaRow = document.createElement('div');
      metaRow.className = 'h-detour-item__meta';

      const hopPill = document.createElement('span');
      const isOneHop = String(d.hop_type || '').startsWith('1-hop');
      hopPill.className = 'h-detour-hop ' + (isOneHop ? 'h-detour-hop--direct' : 'h-detour-hop--task');
      hopPill.textContent = d.hop_type || (isOneHop ? '1-hop Direct' : '2-hop Task Equivalent');
      metaRow.appendChild(hopPill);

      if (d.is_open_source === true) {
        const ossTag = document.createElement('span');
        ossTag.className = 'h-tag h-tag--accent';
        ossTag.textContent = 'Open Source';
        metaRow.appendChild(ossTag);
      }
      if (d.license && d.license !== 'Unknown') {
        const licSpan = document.createElement('span');
        licSpan.className = 'h-detour-item__sub';
        licSpan.textContent = d.license;
        metaRow.appendChild(licSpan);
      }
      if (d.developer && d.developer !== 'Unknown') {
        const devSpan = document.createElement('span');
        devSpan.className = 'h-detour-item__sub';
        devSpan.textContent = `by ${d.developer}`;
        metaRow.appendChild(devSpan);
      }
      card.appendChild(metaRow);

      if (d.graph_path) {
        const pathEl = document.createElement('div');
        pathEl.className = 'h-detour-path';
        pathEl.textContent = d.graph_path;
        card.appendChild(pathEl);
      }

      if (d.reason) {
        const reasonEl = document.createElement('p');
        reasonEl.className = 'h-detour-item__reason';
        reasonEl.textContent = d.reason;
        card.appendChild(reasonEl);
      }

      const integrations = Array.isArray(d.shared_integrations) ? d.shared_integrations.filter(Boolean) : [];
      if (integrations.length > 0) {
        const intWrap = document.createElement('div');
        intWrap.className = 'h-detour-integrations';
        const intLabel = document.createElement('span');
        intLabel.className = 'h-detour-integrations__label';
        intLabel.textContent = 'Shared stack:';
        intWrap.appendChild(intLabel);
        integrations.forEach(intName => {
          const chip = document.createElement('span');
          chip.className = 'h-detour-integrations__chip';
          chip.textContent = intName;
          intWrap.appendChild(chip);
        });
        card.appendChild(intWrap);
      }

      list.appendChild(card);
    });

    bodyEl.appendChild(list);
  }

  async function fetchDetourResults() {
    const bodyEl = document.getElementById('detourModalBody');
    const metaEl = document.getElementById('detourMetaText');
    if (!bodyEl) return;

    const seq = ++detourState.reqSeq;
    if (metaEl) metaEl.textContent = 'Querying Neo4j…';
    renderDetourLoading(bodyEl);

    try {
      const res = await fetch('/api/research/detour', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          tool_name: detourState.toolName,
          tool_id: detourState.toolId,
          open_source_only: detourState.openSourceOnly,
        }),
      });
      if (seq !== detourState.reqSeq) return;
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        const msg = (data && typeof data.error === 'string' && data.error) || 'Failed to query counterfactual detours.';
        if (metaEl) metaEl.textContent = '';
        bodyEl.textContent = '';
        const err = document.createElement('div');
        err.className = 'h-detour-error';
        err.setAttribute('role', 'alert');
        err.textContent = msg;
        bodyEl.appendChild(err);
        return;
      }
      renderDetourResults(bodyEl, data);
    } catch {
      if (seq !== detourState.reqSeq) return;
      if (metaEl) metaEl.textContent = '';
      bodyEl.textContent = '';
      const err = document.createElement('div');
      err.className = 'h-detour-error';
      err.setAttribute('role', 'alert');
      err.textContent = 'Network error querying Neo4j AuraDB detours. Please try again.';
      bodyEl.appendChild(err);
    }
  }

  function openDetourModal(triggerBtn, toolId, toolName) {
    const modal = document.getElementById('detourModal');
    const backdrop = document.getElementById('detourBackdrop');
    const titleEl = document.getElementById('detourModalTitle');
    const ossToggle = document.getElementById('detourOssToggle');
    if (!modal || !backdrop) return;

    closeCollectionPicker(false);
    closeFilterSheet();
    closeSettingsPopover();

    detourState.open = true;
    detourState.toolId = String(toolId || '').trim();
    detourState.toolName = String(toolName || '').trim();
    detourState.triggerEl = triggerBtn || null;
    if (ossToggle) {
      detourState.openSourceOnly = Boolean(ossToggle.checked);
    }
    if (titleEl) {
      titleEl.textContent = detourState.toolName
        ? `Active Detours for ${detourState.toolName}`
        : 'Active Detours';
    }

    backdrop.hidden = false;
    modal.hidden = false;
    modal.setAttribute('aria-hidden', 'false');
    requestAnimationFrame(() => {
      backdrop.classList.add('open');
      modal.classList.add('open');
    });

    const closeBtn = document.getElementById('detourCloseBtn');
    if (closeBtn) setTimeout(() => closeBtn.focus(), 50);

    fetchDetourResults();
  }

  function initCompareAndFollowups() {
    const canvas = document.querySelector('.h-canvas');
    if (canvas) {
      canvas.addEventListener('click', (e) => {
        const compareBtn = e.target.closest('.h-card__compare');
        if (compareBtn) {
          e.preventDefault();
          toggleCardCompare(compareBtn);
          return;
        }
        const detourBtn = e.target.closest('.h-detour-trigger');
        if (detourBtn) {
          e.preventDefault();
          const card = detourBtn.closest('.h-card');
          const toolId = detourBtn.dataset.toolId || (card && card.dataset.toolId) || '';
          const toolName = detourBtn.dataset.toolName || (card && card.dataset.toolName) || '';
          openDetourModal(detourBtn, toolId, toolName);
          return;
        }
        const refreshBtn = e.target.closest('.h-research-telemetry__refresh');
        if (refreshBtn) {
          e.preventDefault();
          handleRefreshResearchGraph(refreshBtn);
          return;
        }
        const retryBtn = e.target.closest('.h-recovery__btn--retry');
        if (retryBtn) {
          const container = retryBtn.closest('.h-empty, .h-error-banner');
          const payload = getRecoveryMetadata(container);
          if (payload && payload.q && typeof window.fetch === 'function' && typeof window.ReadableStream === 'function') {
            e.preventDefault();
            applyControlState(payload, { persistEngine: false, syncComposer: false });
            startAsyncDiscovery(payload.q, {
              engine: payload.engine,
              filters: payload.filters,
              category: payload.category,
            });
          }
          return;
        }
        const broadenBtn = e.target.closest('.h-recovery__btn--broaden');
        if (broadenBtn) {
          const container = broadenBtn.closest('.h-empty, .h-error-banner');
          const payload = getRecoveryMetadata(container);
          const nextPlan = payload ? broadenRecoveryParams(payload) : null;
          if (nextPlan && typeof window.fetch === 'function' && typeof window.ReadableStream === 'function') {
            e.preventDefault();
            applyControlState(nextPlan, { persistEngine: true, syncComposer: false });
            startAsyncDiscovery(nextPlan.q, {
              engine: nextPlan.engine,
              filters: nextPlan.filters,
              category: nextPlan.category,
            });
          }
          return;
        }
        const followupPill = e.target.closest('.h-followup-pill');
        if (followupPill) {
          const fq = (followupPill.dataset.followup || followupPill.value || followupPill.textContent || '').trim();
          if (!fq) return;
          if (typeof window.fetch === 'function' && typeof window.ReadableStream === 'function') {
            e.preventDefault();
            if (isCompareStripOpen()) {
              closeCompareStrip(false);
            }
            startAsyncDiscovery(fq);
          }
        }
      });
    }

    const openBtn = document.getElementById('compareOpenBtn');
    const barClearBtn = document.getElementById('compareBarClearBtn');
    const clearBtn = document.getElementById('compareClearBtn');
    const closeBtn = document.getElementById('compareCloseBtn');
    if (openBtn) openBtn.addEventListener('click', openCompareStrip);
    if (barClearBtn) barClearBtn.addEventListener('click', () => clearCompareSelection(true));
    if (clearBtn) clearBtn.addEventListener('click', () => clearCompareSelection(true));
    if (closeBtn) closeBtn.addEventListener('click', () => closeCompareStrip(true));

    const detourCloseBtn = document.getElementById('detourCloseBtn');
    const detourBackdrop = document.getElementById('detourBackdrop');
    const detourOssToggle = document.getElementById('detourOssToggle');
    if (detourCloseBtn) detourCloseBtn.addEventListener('click', () => closeDetourModal(true));
    if (detourBackdrop) detourBackdrop.addEventListener('click', () => closeDetourModal(true));
    if (detourOssToggle) {
      detourOssToggle.addEventListener('change', () => {
        detourState.openSourceOnly = Boolean(detourOssToggle.checked);
        if (detourState.open) fetchDetourResults();
      });
    }

    window.addEventListener('resize', positionCompareRoot);
    syncCompareCardsUI();
    renderCompareUI();
  }

  function createRecommendationCard(item) {
    const normalizedMeta = normalizeCompareTool(item);
    const safeUrl = normalizedMeta.url;
    const displayName = normalizedMeta.name;
    const domain = normalizedMeta.domain;

    const card = document.createElement('article');
    card.className = 'h-card';
    card.setAttribute('role', 'listitem');
    cardMetadataMap.set(card, normalizedMeta);

    const header = document.createElement('div');
    header.className = 'h-card__header';

    const iconWrap = document.createElement('div');
    iconWrap.className = 'h-card__icon';
    iconWrap.setAttribute('aria-hidden', 'true');

    const fallback = document.createElement('span');
    fallback.className = 'h-card__icon-fallback';
    fallback.appendChild(createSvgIcon('globe', 18));

    if (domain) {
      const img = document.createElement('img');
      img.src = 'https://www.google.com/s2/favicons?domain=' + encodeURIComponent(domain) + '&sz=64';
      img.alt = '';
      img.loading = 'lazy';
      img.addEventListener('error', () => {
        img.style.display = 'none';
        fallback.style.display = 'flex';
      });
      iconWrap.appendChild(img);
    } else {
      fallback.style.display = 'flex';
    }
    iconWrap.appendChild(fallback);

    const meta = document.createElement('div');
    meta.className = 'h-card__meta';
    const nameEl = document.createElement('div');
    nameEl.className = 'h-card__name';
    nameEl.textContent = displayName;
    meta.appendChild(nameEl);

    if (item && item.tagline) {
      const taglineEl = document.createElement('div');
      taglineEl.className = 'h-card__tagline';
      taglineEl.textContent = item.tagline;
      meta.appendChild(taglineEl);
    }

    const domainEl = document.createElement('div');
    domainEl.className = 'h-card__domain';
    domainEl.textContent = domain || (safeUrl ? safeUrl.slice(0, 55) : '');
    meta.appendChild(domainEl);

    const actions = document.createElement('div');
    actions.className = 'h-card__actions';

    const compareBtn = document.createElement('button');
    compareBtn.className = 'h-card__btn h-card__compare';
    compareBtn.type = 'button';
    compareBtn.setAttribute('aria-label', 'Compare ' + displayName);
    compareBtn.setAttribute('aria-pressed', 'false');
    compareBtn.setAttribute('data-tooltip', 'Compare');
    compareBtn.appendChild(createSvgIcon('compare', 16));
    actions.appendChild(compareBtn);

    if (safeUrl) {
      const collectBtn = document.createElement('button');
      collectBtn.className = 'h-card__btn h-card__collect';
      collectBtn.type = 'button';
      collectBtn.dataset.url = safeUrl;
      collectBtn.dataset.title = displayName;
      collectBtn.setAttribute('aria-label', 'Choose collection for ' + displayName);
      collectBtn.setAttribute('aria-expanded', 'false');
      collectBtn.setAttribute('aria-haspopup', 'dialog');
      collectBtn.setAttribute('data-tooltip', 'Collections');
      collectBtn.appendChild(createSvgIcon('folderPlus', 16));
      actions.appendChild(collectBtn);

      const bookmarkBtn = document.createElement('button');
      bookmarkBtn.className = 'h-card__btn h-card__bookmark';
      bookmarkBtn.type = 'button';
      bookmarkBtn.dataset.url = safeUrl;
      bookmarkBtn.dataset.title = displayName;
      bookmarkBtn.setAttribute('aria-label', 'Bookmark ' + displayName);
      bookmarkBtn.setAttribute('aria-pressed', 'false');
      bookmarkBtn.setAttribute('data-tooltip', 'Save');
      bookmarkBtn.appendChild(createSvgIcon('bookmark', 16));
      actions.appendChild(bookmarkBtn);

      const visitLink = document.createElement('a');
      visitLink.className = 'h-card__btn';
      visitLink.href = safeUrl;
      visitLink.target = '_blank';
      visitLink.rel = 'noopener noreferrer';
      visitLink.setAttribute('aria-label', 'Visit ' + displayName);
      visitLink.setAttribute('data-tooltip', 'Visit');
      visitLink.appendChild(createSvgIcon('external', 16));
      actions.appendChild(visitLink);
    }

    header.appendChild(iconWrap);
    header.appendChild(meta);
    header.appendChild(actions);
    card.appendChild(header);

    if (item && typeof item.best_for === 'string' && item.best_for.trim()) {
      const bestForEl = document.createElement('div');
      bestForEl.className = 'h-card__best-for';
      const bfLabel = document.createElement('span');
      bfLabel.className = 'h-card__best-for-label';
      bfLabel.textContent = 'Best for';
      const bfText = document.createElement('span');
      bfText.className = 'h-card__best-for-text';
      bfText.textContent = item.best_for.trim();
      bestForEl.appendChild(bfLabel);
      bestForEl.appendChild(bfText);
      card.appendChild(bestForEl);
    }

    if (item && typeof item.snippet === 'string' && item.snippet.trim()) {
      const snippetEl = document.createElement('p');
      snippetEl.className = 'h-card__snippet';
      snippetEl.textContent = item.snippet;
      card.appendChild(snippetEl);
    }

    const prosList = item && Array.isArray(item.pros) ? item.pros.filter(p => typeof p === 'string' && p.trim()) : [];
    const consList = item && Array.isArray(item.cons) ? item.cons.filter(c => typeof c === 'string' && c.trim()) : [];

    if (prosList.length > 0 || consList.length > 0) {
      const evalWrap = document.createElement('div');
      evalWrap.className = 'h-card__eval';

      function appendEvalList(entries, modifier, markerSymbol, ariaLabel) {
        if (entries.length === 0) return;
        const ul = document.createElement('ul');
        ul.className = 'h-card__eval-list h-card__eval-list--' + modifier;
        ul.setAttribute('aria-label', ariaLabel);
        entries.slice(0, 3).forEach(entry => {
          const li = document.createElement('li');
          li.className = 'h-card__eval-item';
          const marker = document.createElement('span');
          marker.className = 'h-card__eval-marker';
          marker.setAttribute('aria-hidden', 'true');
          marker.textContent = markerSymbol;
          const body = document.createElement('span');
          body.textContent = entry.trim();
          li.appendChild(marker);
          li.appendChild(body);
          ul.appendChild(li);
        });
        evalWrap.appendChild(ul);
      }

      appendEvalList(prosList, 'pros', '+', 'Pros');
      appendEvalList(consList, 'cons', '−', 'Cons');
      card.appendChild(evalWrap);
    } else if (item && Array.isArray(item.features) && item.features.length > 0) {
      const featuresWrap = document.createElement('div');
      featuresWrap.className = 'h-card__features';
      item.features.forEach(feat => {
        if (!feat) return;
        const featEl = document.createElement('span');
        featEl.className = 'h-card__feature';
        featEl.textContent = feat;
        featuresWrap.appendChild(featEl);
      });
      if (featuresWrap.childElementCount > 0) {
        card.appendChild(featuresWrap);
      }
    }

    const PRICING_LABELS = {
      free: 'Free',
      freemium: 'Freemium',
      paid: 'Paid',
      'open-source': 'Open Source',
    };
    const pmRaw = item && typeof item.pricing_model === 'string' ? item.pricing_model.trim().toLowerCase() : '';
    const pmKnown = pmRaw && pmRaw !== 'unknown' && PRICING_LABELS[pmRaw] ? PRICING_LABELS[pmRaw] : '';
    const pricingDisplay = pmKnown || (item && item.pricing) || '';
    const showOsBadge = Boolean(item && item.open_source === true && pmRaw !== 'open-source');
    const showApiBadge = Boolean(item && item.has_api === true);

    const tagsWrap = document.createElement('div');
    tagsWrap.className = 'h-card__tags';
    let hasBadge = false;

    if (pricingDisplay) {
      const pricingEl = document.createElement('span');
      pricingEl.className = 'h-tag h-tag--pricing';
      pricingEl.textContent = pricingDisplay;
      tagsWrap.appendChild(pricingEl);
      hasBadge = true;
    }
    if (showOsBadge) {
      const osEl = document.createElement('span');
      osEl.className = 'h-tag h-tag--accent';
      osEl.textContent = 'Open Source';
      tagsWrap.appendChild(osEl);
      hasBadge = true;
    }
    if (showApiBadge) {
      const apiEl = document.createElement('span');
      apiEl.className = 'h-tag h-tag--accent';
      apiEl.textContent = 'API';
      tagsWrap.appendChild(apiEl);
      hasBadge = true;
    }
    if ((!item || !item.structured) && !showOsBadge && !showApiBadge && item && Array.isArray(item.tags)) {
      item.tags.forEach(tag => {
        if (!tag) return;
        const tagEl = document.createElement('span');
        tagEl.className = 'h-tag h-tag--accent';
        tagEl.textContent = tag;
        tagsWrap.appendChild(tagEl);
        hasBadge = true;
      });
    }
    if (!hasBadge) {
      const fallbackTag = document.createElement('span');
      fallbackTag.className = 'h-tag h-tag--accent';
      fallbackTag.textContent = 'Web Result';
      tagsWrap.appendChild(fallbackTag);
    }
    card.appendChild(tagsWrap);

    if (item && item.research_meta && typeof item.research_meta === 'object') {
      const rm = item.research_meta;
      const hs = String(rm.health_status || 'ACTIVE').toUpperCase();
      card.dataset.toolId = String(rm.tool_id || '');
      card.dataset.toolName = displayName;

      const rBar = document.createElement('div');
      rBar.className = 'h-card__research-bar';

      const driftBadge = document.createElement('span');
      driftBadge.className = 'h-drift-badge h-drift-badge--' + hs.toLowerCase() + ' tabular-nums';
      driftBadge.textContent = `${hs} · Drift ${Number(rm.drift_score || 0).toFixed(2)}`;
      rBar.appendChild(driftBadge);

      if (rm.developer) {
        const metaInfo = document.createElement('span');
        metaInfo.className = 'h-card__research-meta';
        metaInfo.textContent = rm.license && rm.license !== 'Unknown'
          ? `${rm.developer} · ${rm.license}`
          : rm.developer;
        rBar.appendChild(metaInfo);
      }
      card.appendChild(rBar);

      if (rm.detour_eligible !== false) {
        const dRow = document.createElement('div');
        dRow.className = 'h-card__detour-row';
        const dBtn = document.createElement('button');
        dBtn.type = 'button';
        dBtn.className = 'h-detour-trigger' + (hs === 'STALE' || hs === 'ZOMBIE' ? ' h-detour-trigger--alert' : '');
        dBtn.dataset.toolId = String(rm.tool_id || '');
        dBtn.dataset.toolName = displayName;
        dBtn.setAttribute('aria-label', 'Find active detour for ' + displayName);
        dBtn.textContent = 'Find Active Detour';
        dRow.appendChild(dBtn);
        card.appendChild(dRow);
      }
    }

    return card;
  }

  function ensureStreamContainer() {
    const content = document.querySelector('.h-canvas__content');
    if (!content) return null;
    let stream = content.querySelector('.h-stream');
    if (!stream) {
      const landing = content.querySelector('.h-landing');
      if (landing) landing.remove();
      stream = document.createElement('div');
      stream.className = 'h-stream';
      stream.setAttribute('role', 'log');
      stream.setAttribute('aria-label', 'Discovery conversation');
      content.appendChild(stream);
    }
    return stream;
  }

  function createStreamingTurn(question, filters, category, engine) {
    const stream = ensureStreamContainer();
    if (!stream) return null;

    const turn = document.createElement('section');
    turn.className = 'h-turn';

    const promptWrap = document.createElement('div');
    promptWrap.className = 'h-user-prompt';
    const bubble = document.createElement('div');
    bubble.className = 'h-user-prompt__bubble';
    bubble.textContent = question;
    promptWrap.appendChild(bubble);

    if ((filters && filters.length) || category) {
      const meta = document.createElement('div');
      meta.className = 'h-user-prompt__meta';
      (filters || []).forEach(f => {
        const tag = document.createElement('span');
        tag.className = 'h-user-prompt__tag';
        tag.textContent = FILTER_LABELS[f] || f;
        meta.appendChild(tag);
      });
      if (category) {
        const catTag = document.createElement('span');
        catTag.className = 'h-user-prompt__tag';
        catTag.textContent = category;
        meta.appendChild(catTag);
      }
      promptWrap.appendChild(meta);
    }
    turn.appendChild(promptWrap);

    const responseWrap = document.createElement('div');
    responseWrap.className = 'h-ai-response';

    const header = document.createElement('div');
    header.className = 'h-ai-response__header';
    const dot = document.createElement('span');
    dot.className = 'h-ai-response__dot';
    dot.setAttribute('aria-hidden', 'true');
    const title = document.createElement('span');
    title.textContent = 'Heravia Discovery';
    header.appendChild(dot);
    header.appendChild(title);
    responseWrap.appendChild(header);

    const bodySlot = document.createElement('div');
    const stageCtrl = createStageIndicator(engine);
    bodySlot.appendChild(stageCtrl.element);
    bodySlot.appendChild(createSkeletonCardsGrid(engine === 'fast' ? 3 : 4));
    responseWrap.appendChild(bodySlot);

    turn.appendChild(responseWrap);
    stream.appendChild(turn);

    return { turn, bodySlot, stageCtrl };
  }

  function setComposerBusy(isBusy) {
    const form = document.getElementById('discoveryForm');
    const composer = form ? form.querySelector('.h-composer') || form : null;
    const submitBtn = document.getElementById('submitBtn');
    const loadingEl = document.getElementById('loadingIndicator');

    if (submitBtn) {
      submitBtn.classList.toggle('h-composer__submit--loading', isBusy);
      submitBtn.setAttribute('aria-busy', isBusy ? 'true' : 'false');
    }
    if (composer) composer.classList.toggle('is-loading', isBusy);
    if (loadingEl) loadingEl.style.display = 'none';
    updateSubmitState();
  }

  function parseSseFrames(rawBuffer) {
    const normalized = rawBuffer.replace(/\r\n/g, '\n');
    const parts = normalized.split('\n\n');
    const remainder = parts.pop();
    const events = [];

    parts.forEach(block => {
      if (!block.trim()) return;
      let eventName = 'message';
      const dataLines = [];
      block.split('\n').forEach(line => {
        if (!line || line.startsWith(':')) return;
        if (line.startsWith('event:')) {
          eventName = line.slice(6).trim();
        } else if (line.startsWith('data:')) {
          dataLines.push(line.slice(5).trimStart());
        }
      });
      if (dataLines.length > 0) {
        try {
          events.push({ event: eventName, data: JSON.parse(dataLines.join('\n')) });
        } catch {
          /* ignore malformed SSE frame */
        }
      }
    });

    return { events, remainder };
  }

  async function startAsyncDiscovery(question, options) {
    const opts = options || {};
    const submittedQuestion = typeof question === 'string' ? question.trim() : '';
    if (!submittedQuestion) return;

    const textarea = document.getElementById('composerInput');
    const engineInput = document.getElementById('engineInput');
    const rawEngine = Object.prototype.hasOwnProperty.call(opts, 'engine')
      ? opts.engine
      : (engineInput ? engineInput.value : 'fast');
    const engine = normalizeEngineValue(rawEngine, 'fast');
    const filters = Object.prototype.hasOwnProperty.call(opts, 'filters')
      ? normalizeFilterList(opts.filters)
      : normalizeFilterList(Array.from(activeFilters));
    const category = Object.prototype.hasOwnProperty.call(opts, 'category')
      ? normalizeCategoryValue(opts.category)
      : normalizeCategoryValue(activeCategory);

    const requestRecoveryPayload = {
      q: sanitizeQueryText(submittedQuestion),
      engine,
      filters,
      category,
    };

    closeFilterSheet();
    closeSettingsPopover();

    if (activeController) {
      activeController.abort();
      activeController = null;
    }
    if (activePendingTurn && activePendingTurn.parentNode) {
      activePendingTurn.parentNode.removeChild(activePendingTurn);
      activePendingTurn = null;
    }

    const requestId = ++activeRequestSeq;
    const controller = new AbortController();
    activeController = controller;
    activeDiscoveryQuery = requestRecoveryPayload.q;

    if (!opts.skipPushState) {
      syncUrlState('push', requestRecoveryPayload);
    }

    const pending = createStreamingTurn(submittedQuestion, filters, category, engine);
    if (!pending) return;
    activePendingTurn = pending.turn;

    resetComposerInput();
    setComposerBusy(true);

    pending.turn.scrollIntoView({
      behavior: prefersReducedMotion() ? 'auto' : 'smooth',
      block: 'start',
    });

    let terminalHandled = false;

    try {
      const response = await fetch('/api/discover', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Accept': 'text/event-stream',
        },
        body: JSON.stringify({ question: submittedQuestion, engine, filters, category }),
        signal: controller.signal,
      });

      if (requestId !== activeRequestSeq) return;

      if (!response.ok) {
        let errorMsg = 'Unable to start discovery. Please try again.';
        try {
          const errPayload = await response.json();
          if (errPayload && typeof errPayload.error === 'string' && errPayload.error.trim()) {
            errorMsg = errPayload.error;
          }
        } catch {
          /* keep fallback error message */
        }
        pending.bodySlot.textContent = '';
        pending.bodySlot.appendChild(createErrorBannerNode(errorMsg, requestRecoveryPayload));
        terminalHandled = true;
        activePendingTurn = null;
        return;
      }

      if (!response.body || typeof response.body.getReader !== 'function') {
        throw new Error('Streaming response body unavailable');
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder('utf-8');
      let buffer = '';

      const handleEvent = (evt) => {
        if (requestId !== activeRequestSeq) return;
        const kind = (evt.data && evt.data.stage) || evt.event;

        if (kind === 'searching' || kind === 'drafting' || kind === 'fusing') {
          pending.stageCtrl.setStage(kind, evt.data);
          return;
        }

        if (kind === 'done') {
          terminalHandled = true;
          activePendingTurn = null;
          pending.bodySlot.textContent = '';

          const payload = evt.data || {};
          if (payload.answer === 'No search results found.') {
            pending.bodySlot.appendChild(createEmptyStateNode(requestRecoveryPayload));
          } else if (typeof payload.answer === 'string' && payload.answer.trim()) {
            pending.bodySlot.appendChild(renderSafeProse(payload.answer));
          }

          const snippets = Array.isArray(payload.snippets) ? payload.snippets : [];
          if (snippets.length > 0) {
            if (payload.engine === 'research' && payload.research_telemetry) {
              const telemetryNode = createResearchTelemetryNode(payload.research_telemetry);
              if (telemetryNode) pending.bodySlot.appendChild(telemetryNode);
            }
            const sectionLabel = document.createElement('div');
            sectionLabel.className = 'h-ai-response__section-label';
            sectionLabel.textContent = 'Recommended Tools';
            pending.bodySlot.appendChild(sectionLabel);

            const grid = document.createElement('div');
            grid.className = 'h-cards h-cards--grid';
            grid.setAttribute('role', 'list');
            grid.setAttribute('aria-label', 'Recommended tools');
            snippets.forEach(item => {
              grid.appendChild(createRecommendationCard(item));
            });
            pending.bodySlot.appendChild(grid);
            syncCardBookmarkButtons();
            syncCompareCardsUI();
          }

          const followups = Array.isArray(payload.followups) ? payload.followups : [];
          if (snippets.length > 0 && followups.length > 0) {
            pending.bodySlot.appendChild(createFollowupsBar(followups));
          }

          if (typeof payload.sid === 'string' && payload.sid.trim()) {
            activeSessionId = payload.sid.trim();
          }
          if (typeof payload.answer === 'string' && payload.answer.trim()) {
            hasSessionTurns = true;
          }
          syncExportControls();
          if (Array.isArray(payload.history)) {
            renderDrawerRecent(payload.history);
          }
          if (textarea) {
            textarea.placeholder = 'Ask a follow-up or discover another tool…';
          }
          return;
        }

        if (kind === 'error') {
          terminalHandled = true;
          activePendingTurn = null;
          pending.bodySlot.textContent = '';
          const errText = evt.data && typeof evt.data.error === 'string' ? evt.data.error : '';
          pending.bodySlot.appendChild(createErrorBannerNode(errText, requestRecoveryPayload));
        }
      };

      while (true) {
        const chunk = await reader.read();
        if (chunk.done) {
          buffer += decoder.decode();
          if (buffer.trim()) {
            const flushed = parseSseFrames(buffer + '\n\n');
            flushed.events.forEach(handleEvent);
          }
          break;
        }
        buffer += decoder.decode(chunk.value, { stream: true });
        const parsed = parseSseFrames(buffer);
        buffer = parsed.remainder;
        parsed.events.forEach(handleEvent);
        if (requestId !== activeRequestSeq) {
          try { await reader.cancel(); } catch { /* ignore */ }
          break;
        }
      }

      if (!terminalHandled && requestId === activeRequestSeq) {
        activePendingTurn = null;
        pending.bodySlot.textContent = '';
        pending.bodySlot.appendChild(
          createErrorBannerNode('Connection closed before discovery finished. Please try again.', requestRecoveryPayload)
        );
      }
    } catch (err) {
      if (err && err.name === 'AbortError') {
        return;
      }
      if (requestId === activeRequestSeq && !terminalHandled) {
        activePendingTurn = null;
        pending.bodySlot.textContent = '';
        pending.bodySlot.appendChild(
          createErrorBannerNode('Network interruption during discovery. Please try again.', requestRecoveryPayload)
        );
      }
    } finally {
      if (requestId === activeRequestSeq) {
        activeController = null;
        setComposerBusy(false);
      }
    }
  }

  /* ═══════════════════════════════════════════════════════════
     FLOATING COMPOSER
     ═══════════════════════════════════════════════════════════ */
  function resizeComposer() {
    const textarea = document.getElementById('composerInput');
    if (!textarea) return;
    textarea.style.height = '';
    if (textarea.value || textarea.scrollHeight > textarea.clientHeight + 2) {
      textarea.style.height = 'auto';
      const nextHeight = Math.min(textarea.scrollHeight, 150);
      textarea.style.height = nextHeight + 'px';
      textarea.style.overflowY = textarea.scrollHeight > 150 ? 'auto' : 'hidden';
    } else {
      textarea.style.overflowY = 'hidden';
    }
    const sheet = document.getElementById('filterSheet');
    if (sheet && sheet.classList.contains('open')) {
      positionFilterSheet();
    }
    positionCompareRoot();
  }

  function resetComposerInput() {
    const textarea = document.getElementById('composerInput');
    if (!textarea) return;
    textarea.value = '';
    resizeComposer();
    updateSubmitState();
  }

  function abortActiveDiscovery() {
    if (!activeController) return false;
    activeRequestSeq++;
    const ctrl = activeController;
    activeController = null;
    ctrl.abort();
    if (activePendingTurn && activePendingTurn.parentNode) {
      activePendingTurn.parentNode.removeChild(activePendingTurn);
      activePendingTurn = null;
    }
    setComposerBusy(false);
    return true;
  }

  function updateSubmitState() {
    const textarea = document.getElementById('composerInput');
    const submitBtn = document.getElementById('submitBtn');
    if (textarea && submitBtn) {
      const hasText = Boolean(textarea.value.trim());
      submitBtn.disabled = !hasText;
      if (activeController) {
        submitBtn.classList.toggle('h-composer__submit--loading', !hasText);
      }
    }
  }

  function initComposer() {
    const textarea = document.getElementById('composerInput');
    const form = document.getElementById('discoveryForm');
    const composer = document.querySelector('.h-composer');
    const submitBtn = document.getElementById('submitBtn');

    if (!textarea) return;

    textarea.addEventListener('input', () => {
      resizeComposer();
      updateSubmitState();
    });

    // Resize on viewport changes (prevents wrapped placeholder clipping on mobile)
    window.addEventListener('resize', resizeComposer);
    if (document.fonts && document.fonts.ready) {
      document.fonts.ready.then(resizeComposer);
    }

    // Enter submits (Shift+Enter adds newline)
    textarea.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault();
        if (textarea.value.trim() && form) {
          form.requestSubmit ? form.requestSubmit() : form.submit();
        }
      }
    });

    if (form) {
      form.addEventListener('submit', (e) => {
        const question = textarea.value.trim();
        if (!question) {
          e.preventDefault();
          updateSubmitState();
          return;
        }
        if (typeof window.fetch === 'function' && typeof window.ReadableStream === 'function') {
          e.preventDefault();
          startAsyncDiscovery(question);
          return;
        }
        // Progressive enhancement fallback for environments without streaming fetch
        if (submitBtn) {
          submitBtn.disabled = true;
          submitBtn.classList.add('h-composer__submit--loading');
        }
        if (composer) composer.classList.add('is-loading');
        const loadingEl = document.getElementById('loadingIndicator');
        if (loadingEl) loadingEl.style.display = 'flex';
      });
    }

    resizeComposer();
    updateSubmitState();
  }

  /* ═══════════════════════════════════════════════════════════
     FILTER SHEET (Free Only, Open Source, Has API, Category)
     ═══════════════════════════════════════════════════════════ */
  const FILTERS = [
    { id: 'free', label: 'Free Only' },
    { id: 'opensource', label: 'Open Source' },
    { id: 'api', label: 'Has API' },
  ];
  let activeFilters = new Set();
  let activeCategory = '';

  function positionFilterSheet() {
    const composer = document.querySelector('.h-composer');
    const sheet = document.getElementById('filterSheet');
    if (!composer || !sheet) return;
    const composerRect = composer.getBoundingClientRect();
    sheet.style.bottom = (window.innerHeight - composerRect.top + 10) + 'px';
    sheet.style.left = composerRect.left + 'px';
  }

  function closeFilterSheet() {
    const trigger = document.getElementById('filterTrigger');
    const sheet = document.getElementById('filterSheet');
    if (sheet) {
      sheet.classList.remove('open');
      sheet.setAttribute('aria-hidden', 'true');
    }
    if (trigger) trigger.setAttribute('aria-expanded', 'false');
  }

  function syncHiddenFilterInputs() {
    const filtersInput = document.getElementById('filtersInput');
    const categoryInput = document.getElementById('categoryInput');
    if (filtersInput) filtersInput.value = Array.from(activeFilters).join(',');
    if (categoryInput) categoryInput.value = activeCategory;
  }

  function renderFilterPills() {
    const container = document.getElementById('activePills');
    if (!container) return;
    container.innerHTML = '';

    FILTERS.filter(f => activeFilters.has(f.id)).forEach(f => {
      const pill = document.createElement('button');
      pill.type = 'button';
      pill.className = 'h-pill';
      pill.setAttribute('aria-label', `Remove ${f.label} filter`);
      pill.textContent = f.label;

      const x = document.createElement('span');
      x.className = 'h-pill__remove';
      x.setAttribute('aria-hidden', 'true');
      x.textContent = '×';
      pill.appendChild(x);

      pill.addEventListener('click', () => {
        activeFilters.delete(f.id);
        const opt = document.querySelector(`.h-filter-sheet__option[data-filter="${f.id}"]`);
        if (opt) {
          opt.classList.remove('active');
          opt.setAttribute('aria-checked', 'false');
        }
        syncHiddenFilterInputs();
        renderFilterPills();
        updateFilterTrigger();
        syncUrlState('replace');
      });

      container.appendChild(pill);
    });

    if (activeCategory) {
      const pill = document.createElement('button');
      pill.type = 'button';
      pill.className = 'h-pill';
      pill.setAttribute('aria-label', `Remove ${activeCategory} category filter`);
      pill.textContent = activeCategory;

      const x = document.createElement('span');
      x.className = 'h-pill__remove';
      x.setAttribute('aria-hidden', 'true');
      x.textContent = '×';
      pill.appendChild(x);

      pill.addEventListener('click', () => {
        activeCategory = '';
        document.querySelectorAll('.h-filter-cat').forEach(btn => {
          const isAll = btn.dataset.category === '';
          btn.classList.toggle('active', isAll);
          btn.setAttribute('aria-pressed', isAll ? 'true' : 'false');
        });
        syncHiddenFilterInputs();
        renderFilterPills();
        updateFilterTrigger();
        syncUrlState('replace');
      });

      container.appendChild(pill);
    }

    const sheet = document.getElementById('filterSheet');
    if (sheet && sheet.classList.contains('open')) {
      positionFilterSheet();
    }
    positionCompareRoot();
  }

  function updateFilterTrigger() {
    const trigger = document.getElementById('filterTrigger');
    if (trigger) {
      trigger.classList.toggle('has-active', activeFilters.size > 0 || Boolean(activeCategory));
    }
  }

  function initFilterSheet() {
    const trigger = document.getElementById('filterTrigger');
    const sheet = document.getElementById('filterSheet');
    if (!trigger || !sheet) return;

    // Hydrate initial state from hidden form fields (preserved across POST renders)
    const filtersInput = document.getElementById('filtersInput');
    const categoryInput = document.getElementById('categoryInput');
    if (filtersInput && filtersInput.value) {
      filtersInput.value.split(',').map(s => s.trim()).filter(Boolean).forEach(id => activeFilters.add(id));
    }
    if (categoryInput && categoryInput.value) {
      activeCategory = categoryInput.value.trim();
    }

    sheet.querySelectorAll('.h-filter-sheet__option').forEach(opt => {
      const filterId = opt.dataset.filter;
      const isActive = activeFilters.has(filterId);
      opt.classList.toggle('active', isActive);
      opt.setAttribute('aria-checked', isActive ? 'true' : 'false');

      opt.addEventListener('click', () => {
        if (activeFilters.has(filterId)) {
          activeFilters.delete(filterId);
        } else {
          activeFilters.add(filterId);
        }
        const next = activeFilters.has(filterId);
        opt.classList.toggle('active', next);
        opt.setAttribute('aria-checked', next ? 'true' : 'false');
        syncHiddenFilterInputs();
        renderFilterPills();
        updateFilterTrigger();
        syncUrlState('replace');
      });
    });

    sheet.querySelectorAll('.h-filter-cat').forEach(catBtn => {
      const cat = catBtn.dataset.category || '';
      const isActive = cat === activeCategory;
      catBtn.classList.toggle('active', isActive);
      catBtn.setAttribute('aria-pressed', isActive ? 'true' : 'false');

      catBtn.addEventListener('click', () => {
        activeCategory = cat;
        sheet.querySelectorAll('.h-filter-cat').forEach(btn => {
          const matched = (btn.dataset.category || '') === activeCategory;
          btn.classList.toggle('active', matched);
          btn.setAttribute('aria-pressed', matched ? 'true' : 'false');
        });
        syncHiddenFilterInputs();
        renderFilterPills();
        updateFilterTrigger();
        syncUrlState('replace');
      });
    });

    trigger.addEventListener('click', (e) => {
      e.stopPropagation();
      closeSettingsPopover();
      const willOpen = !sheet.classList.contains('open');
      if (willOpen) {
        positionFilterSheet();
        sheet.classList.add('open');
        sheet.setAttribute('aria-hidden', 'false');
        trigger.setAttribute('aria-expanded', 'true');
      } else {
        closeFilterSheet();
      }
    });

    window.addEventListener('resize', () => {
      if (sheet.classList.contains('open')) positionFilterSheet();
    });

    document.addEventListener('click', (e) => {
      if (sheet.classList.contains('open') && !sheet.contains(e.target) && !trigger.contains(e.target)) {
        closeFilterSheet();
      }
    });

    renderFilterPills();
    updateFilterTrigger();
  }

  /* ═══════════════════════════════════════════════════════════
     SUGGESTION CHIPS
     ═══════════════════════════════════════════════════════════ */
  function initChips() {
    document.querySelectorAll('.h-chip').forEach(chip => {
      chip.addEventListener('click', () => {
        const textarea = document.getElementById('composerInput');
        if (textarea) {
          textarea.value = chip.textContent.trim();
          resizeComposer();
          updateSubmitState();
          textarea.focus();
        }
      });
    });
  }

  /* ═══════════════════════════════════════════════════════════
     NAMED COLLECTIONS, BOOKMARKS CACHE & EXPORT
     ═══════════════════════════════════════════════════════════ */
  const BOOKMARKS_KEY = 'heravia-bookmarks';
  const BOOKMARKS_MIGRATED_KEY = 'heravia-bookmarks-migrated-v1';
  const ACTIVE_COLLECTION_KEY = 'heravia-active-collection';
  const TRACKING_QUERY_PARAMS = new Set(['fbclid', 'gclid', 'mc_cid', 'mc_eid', 'ref']);

  let collectionsState = [];
  let activeCollectionId = localStorage.getItem(ACTIVE_COLLECTION_KEY) || '';
  let expandedCollectionIds = new Set();
  let renamingCollectionId = '';
  let isOfflineCollectionsFallback = false;
  let pickerState = {
    open: false,
    toolMeta: null,
    triggerEl: null,
  };

  function canonicalizeUrl(rawUrl) {
    if (!isSafeHttpUrl(rawUrl)) return '';
    try {
      const parsed = new URL(String(rawUrl).trim());
      const scheme = parsed.protocol.toLowerCase();
      let host = parsed.host.toLowerCase();
      if (host.startsWith('www.')) host = host.slice(4);
      const path = parsed.pathname.replace(/\/+$/, '');
      const kept = [];
      parsed.searchParams.forEach((val, key) => {
        const lower = key.toLowerCase();
        if (!lower.startsWith('utm_') && !TRACKING_QUERY_PARAMS.has(lower)) {
          kept.push([key, val]);
        }
      });
      kept.sort((a, b) => (a[0] === b[0] ? a[1].localeCompare(b[1]) : a[0].localeCompare(b[0])));
      const qs = new URLSearchParams(kept).toString();
      return `${scheme}//${host}${path}${qs ? '?' + qs : ''}`;
    } catch {
      return '';
    }
  }

  function getBookmarks() {
    try {
      const parsed = JSON.parse(localStorage.getItem(BOOKMARKS_KEY) || '[]');
      return Array.isArray(parsed) ? parsed : [];
    } catch {
      return [];
    }
  }

  function saveBookmarks(bookmarks) {
    try {
      localStorage.setItem(BOOKMARKS_KEY, JSON.stringify(bookmarks));
    } catch {
      /* ignore quota error */
    }
  }

  function syncOfflineBookmarksCache() {
    if (isOfflineCollectionsFallback) return;
    const seen = new Set();
    const flat = [];
    collectionsState.forEach(col => {
      (col.items || []).forEach(item => {
        const can = item.canonical_url || canonicalizeUrl(item.url);
        if (!can || seen.has(can)) return;
        seen.add(can);
        flat.push({
          url: item.url,
          title: item.name || item.title || item.domain || item.url,
          name: item.name || item.title || '',
          domain: item.domain || '',
          tagline: item.tagline || '',
          pricing: item.pricing || '',
          pricing_model: item.pricing_model || 'unknown',
          open_source: item.open_source ?? null,
          has_api: item.has_api ?? null,
          best_for: item.best_for || '',
          pros: Array.isArray(item.pros) ? item.pros : [],
          cons: Array.isArray(item.cons) ? item.cons : [],
        });
      });
    });
    saveBookmarks(flat);
  }

  function ensureValidActiveCollectionId() {
    if (collectionsState.length === 0) {
      activeCollectionId = '';
      localStorage.removeItem(ACTIVE_COLLECTION_KEY);
      return '';
    }
    const exists = collectionsState.some(c => c.id === activeCollectionId);
    if (exists) return activeCollectionId;
    const savedDefault = collectionsState.find(c => (c.name || '').toLowerCase() === 'saved tools');
    activeCollectionId = savedDefault ? savedDefault.id : collectionsState[0].id;
    localStorage.setItem(ACTIVE_COLLECTION_KEY, activeCollectionId);
    expandedCollectionIds.add(activeCollectionId);
    return activeCollectionId;
  }

  function findItemInCollection(col, rawUrl) {
    if (!col || !Array.isArray(col.items)) return null;
    const target = canonicalizeUrl(rawUrl);
    if (!target) return null;
    return col.items.find(it => (it.canonical_url || canonicalizeUrl(it.url)) === target) || null;
  }

  function isUrlSavedAnywhere(rawUrl) {
    if (isOfflineCollectionsFallback) {
      const target = canonicalizeUrl(rawUrl);
      return getBookmarks().some(b => canonicalizeUrl(b.url) === target);
    }
    return collectionsState.some(col => Boolean(findItemInCollection(col, rawUrl)));
  }

  function syncExportControls() {
    const canExportSession = Boolean(activeSessionId && hasSessionTurns);
    const mdHref = canExportSession ? `/api/export/${encodeURIComponent(activeSessionId)}?type=session&format=md` : '#';
    const jsonHref = canExportSession ? `/api/export/${encodeURIComponent(activeSessionId)}?type=session&format=json` : '#';

    const drawerGroup = document.getElementById('drawerSessionExport');
    const drawerMd = document.getElementById('drawerExportMd');
    const drawerJson = document.getElementById('drawerExportJson');
    if (drawerGroup) drawerGroup.hidden = !canExportSession;
    if (drawerMd) drawerMd.href = mdHref;
    if (drawerJson) drawerJson.href = jsonHref;

    const settingsGroup = document.getElementById('settingsExportGroup');
    const settingsMd = document.getElementById('settingsExportMd');
    const settingsJson = document.getElementById('settingsExportJson');
    if (settingsGroup) settingsGroup.hidden = !canExportSession;
    if (settingsMd) settingsMd.href = mdHref;
    if (settingsJson) settingsJson.href = jsonHref;
  }

  function showCollectionsFeedback(msg, isError) {
    const el = document.getElementById('collectionsFeedback');
    if (!el) return;
    if (!msg) {
      el.hidden = true;
      el.textContent = '';
      el.classList.remove('is-error');
      return;
    }
    el.textContent = msg;
    el.classList.toggle('is-error', Boolean(isError));
    el.hidden = false;
  }

  function syncCardBookmarkButtons() {
    document.querySelectorAll('.h-card__bookmark').forEach(btn => {
      const saved = isUrlSavedAnywhere(btn.dataset.url || '');
      btn.classList.toggle('bookmarked', saved);
      btn.setAttribute('aria-pressed', saved ? 'true' : 'false');
      const title = btn.dataset.title || 'tool';
      btn.setAttribute('aria-label', saved ? `Remove ${title} from saved collections` : `Bookmark ${title}`);
    });
  }

  function extractToolPayloadFromButton(btn) {
    const card = btn ? btn.closest('.h-card') : null;
    if (card) {
      const meta = getCardCompareMetadata(card);
      if (meta && isSafeHttpUrl(meta.url)) {
        return {
          url: meta.url,
          name: meta.name,
          title: meta.name,
          domain: meta.domain || '',
          tagline: meta.tagline || '',
          pricing: meta.pricing || '',
          pricing_model: meta.pricing_model || 'unknown',
          open_source: typeof meta.open_source === 'boolean' ? meta.open_source : null,
          has_api: typeof meta.has_api === 'boolean' ? meta.has_api : null,
          best_for: meta.best_for || '',
          pros: Array.isArray(meta.pros) ? meta.pros : [],
          cons: Array.isArray(meta.cons) ? meta.cons : [],
        };
      }
    }
    const rawUrl = btn && btn.dataset ? btn.dataset.url : '';
    const rawTitle = btn && btn.dataset ? btn.dataset.title : '';
    return {
      url: rawUrl,
      name: rawTitle || rawUrl,
      title: rawTitle || rawUrl,
    };
  }

  async function apiJsonRequest(url, method, body) {
    const opts = {
      method: method || 'GET',
      headers: {},
    };
    if (body !== undefined) {
      opts.headers['Content-Type'] = 'application/json';
      opts.body = JSON.stringify(body);
    }
    const res = await fetch(url, opts);
    let data = null;
    try {
      data = await res.json();
    } catch {
      data = null;
    }
    if (!res.ok) {
      const errMsg = data && typeof data.error === 'string' ? data.error : `Request failed (${res.status})`;
      throw new Error(errMsg);
    }
    return data || {};
  }

  async function refreshCollectionsFromServer() {
    const data = await apiJsonRequest('/api/collections', 'GET');
    isOfflineCollectionsFallback = false;
    collectionsState = Array.isArray(data.collections) ? data.collections : [];
    ensureValidActiveCollectionId();
    syncOfflineBookmarksCache();
    syncCardBookmarkButtons();
    renderCollectionsDrawer();
    if (pickerState.open) renderCollectionPickerList();
  }

  async function migrateLegacyBookmarksIfNeeded() {
    const alreadyMigrated = localStorage.getItem(BOOKMARKS_MIGRATED_KEY) === '1';
    if (alreadyMigrated) return;
    const legacy = getBookmarks().filter(b => b && isSafeHttpUrl(b.url));
    if (legacy.length === 0) return;
    await apiJsonRequest('/api/collections/migrate-bookmarks', 'POST', { items: legacy });
    localStorage.setItem(BOOKMARKS_MIGRATED_KEY, '1');
  }

  async function hydrateCollectionsAndMigrate() {
    try {
      await migrateLegacyBookmarksIfNeeded();
      await refreshCollectionsFromServer();
      showCollectionsFeedback('', false);
    } catch {
      // Offline / unreachable fallback backed by localStorage cache
      isOfflineCollectionsFallback = true;
      syncCardBookmarkButtons();
      renderCollectionsDrawer();
    }
  }

  async function ensureDefaultCollection() {
    const currentId = ensureValidActiveCollectionId();
    if (currentId) {
      return collectionsState.find(c => c.id === currentId) || null;
    }
    const created = await apiJsonRequest('/api/collections', 'POST', { name: 'Saved Tools' });
    if (created.collection) {
      collectionsState.unshift(created.collection);
      activeCollectionId = created.collection.id;
      expandedCollectionIds.add(activeCollectionId);
      localStorage.setItem(ACTIVE_COLLECTION_KEY, activeCollectionId);
      return created.collection;
    }
    return null;
  }

  async function toggleBookmarkIntoActiveCollection(toolPayload) {
    if (!toolPayload || !isSafeHttpUrl(toolPayload.url)) return;
    if (isOfflineCollectionsFallback) {
      let bookmarks = getBookmarks();
      const target = canonicalizeUrl(toolPayload.url);
      const idx = bookmarks.findIndex(b => canonicalizeUrl(b.url) === target);
      if (idx > -1) bookmarks.splice(idx, 1);
      else bookmarks.unshift(toolPayload);
      saveBookmarks(bookmarks);
      syncCardBookmarkButtons();
      renderCollectionsDrawer();
      return;
    }

    const activeCol = await ensureDefaultCollection();
    if (!activeCol) return;
    const existingItem = findItemInCollection(activeCol, toolPayload.url);
    if (existingItem) {
      await apiJsonRequest(`/api/collections/${encodeURIComponent(activeCol.id)}/items/${encodeURIComponent(existingItem.id)}`, 'DELETE');
    } else {
      await apiJsonRequest(`/api/collections/${encodeURIComponent(activeCol.id)}/items`, 'POST', { item: toolPayload });
    }
    await refreshCollectionsFromServer();
  }

  async function toggleToolInSpecificCollection(collectionId, toolPayload) {
    const col = collectionsState.find(c => c.id === collectionId);
    if (!col || !toolPayload || !isSafeHttpUrl(toolPayload.url)) return;
    const existingItem = findItemInCollection(col, toolPayload.url);
    if (existingItem) {
      await apiJsonRequest(`/api/collections/${encodeURIComponent(collectionId)}/items/${encodeURIComponent(existingItem.id)}`, 'DELETE');
    } else {
      await apiJsonRequest(`/api/collections/${encodeURIComponent(collectionId)}/items`, 'POST', { item: toolPayload });
    }
    await refreshCollectionsFromServer();
  }

  function renderOfflineSavedDrawer(container, countEl) {
    const bookmarks = getBookmarks();
    if (countEl) countEl.textContent = bookmarks.length ? String(bookmarks.length) : '';
    container.textContent = '';
    if (bookmarks.length === 0) {
      const empty = document.createElement('div');
      empty.className = 'h-drawer__empty';
      empty.textContent = 'No saved tools yet';
      container.appendChild(empty);
      return;
    }
    bookmarks.slice(0, 20).forEach(b => {
      const row = document.createElement('div');
      row.className = 'h-drawer__saved-row';

      const openBtn = document.createElement('button');
      openBtn.type = 'button';
      openBtn.className = 'h-drawer__item';
      openBtn.title = b.title || b.name || b.url;
      openBtn.appendChild(createSvgIcon('bookmark', 15));
      const label = document.createElement('span');
      label.textContent = b.title || b.name || b.url;
      openBtn.appendChild(label);
      openBtn.addEventListener('click', () => {
        closeDrawer();
        if (isSafeHttpUrl(b.url)) window.open(b.url, '_blank', 'noopener,noreferrer');
      });

      const removeBtn = document.createElement('button');
      removeBtn.type = 'button';
      removeBtn.className = 'h-drawer__remove-btn';
      removeBtn.setAttribute('aria-label', `Remove ${b.title || b.name || 'tool'}`);
      removeBtn.appendChild(createSvgIcon('close', 14));
      removeBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        const target = canonicalizeUrl(b.url);
        const updated = getBookmarks().filter(item => canonicalizeUrl(item.url) !== target);
        saveBookmarks(updated);
        syncCardBookmarkButtons();
        renderCollectionsDrawer();
      });

      row.appendChild(openBtn);
      row.appendChild(removeBtn);
      container.appendChild(row);
    });
  }

  function renderCollectionsDrawer() {
    const container = document.getElementById('drawerCollections');
    const countEl = document.getElementById('savedCount');
    if (!container) return;

    if (isOfflineCollectionsFallback) {
      renderOfflineSavedDrawer(container, countEl);
      return;
    }

    const totalItems = collectionsState.reduce((sum, c) => sum + ((c.items && c.items.length) || 0), 0);
    if (countEl) {
      countEl.textContent = collectionsState.length
        ? `${collectionsState.length}${totalItems ? ' · ' + totalItems : ''}`
        : '';
    }
    container.textContent = '';

    if (collectionsState.length === 0) {
      const empty = document.createElement('div');
      empty.className = 'h-drawer__empty';
      empty.textContent = 'No collections yet — save a card or click + New';
      container.appendChild(empty);
      return;
    }

    const searchInput = document.querySelector('.h-drawer__search-input');
    const filterTerm = searchInput ? searchInput.value.trim().toLowerCase() : '';

    collectionsState.forEach(col => {
      const colItems = Array.isArray(col.items) ? col.items : [];
      const matchingItems = filterTerm
        ? colItems.filter(it => ((it.name || it.title || it.url || '').toLowerCase().includes(filterTerm)))
        : colItems;
      const colMatches = !filterTerm || (col.name || '').toLowerCase().includes(filterTerm) || matchingItems.length > 0;
      if (!colMatches) return;

      const isActive = col.id === activeCollectionId;
      const isExpanded = Boolean(filterTerm) || expandedCollectionIds.has(col.id) || isActive;

      const card = document.createElement('section');
      card.className = 'h-col-card' + (isActive ? ' active' : '');
      card.dataset.collectionId = col.id;

      if (renamingCollectionId === col.id) {
        const form = document.createElement('form');
        form.className = 'h-drawer__inline-form h-col-card__rename-form';
        const input = document.createElement('input');
        input.type = 'text';
        input.className = 'h-drawer__inline-input';
        input.maxLength = 60;
        input.value = col.name;
        input.setAttribute('aria-label', `Rename collection ${col.name}`);

        const saveBtn = document.createElement('button');
        saveBtn.type = 'submit';
        saveBtn.className = 'h-drawer__inline-submit';
        saveBtn.textContent = 'Save';

        const cancelBtn = document.createElement('button');
        cancelBtn.type = 'button';
        cancelBtn.className = 'h-drawer__mini-btn';
        cancelBtn.textContent = 'Cancel';
        cancelBtn.addEventListener('click', () => {
          renamingCollectionId = '';
          renderCollectionsDrawer();
        });

        input.addEventListener('keydown', (e) => {
          if (e.key === 'Escape') {
            e.preventDefault();
            e.stopPropagation();
            renamingCollectionId = '';
            renderCollectionsDrawer();
          }
        });

        form.addEventListener('submit', async (e) => {
          e.preventDefault();
          const nextName = input.value.trim();
          if (!nextName) return;
          try {
            await apiJsonRequest(`/api/collections/${encodeURIComponent(col.id)}`, 'PATCH', { name: nextName });
            renamingCollectionId = '';
            showCollectionsFeedback('', false);
            await refreshCollectionsFromServer();
          } catch (err) {
            showCollectionsFeedback(err.message || 'Unable to rename collection.', true);
          }
        });

        form.appendChild(input);
        form.appendChild(saveBtn);
        form.appendChild(cancelBtn);
        card.appendChild(form);
        container.appendChild(card);
        setTimeout(() => input.focus(), 20);
        return;
      }

      const head = document.createElement('div');
      head.className = 'h-col-card__head';

      const selectBtn = document.createElement('button');
      selectBtn.type = 'button';
      selectBtn.className = 'h-col-card__select';
      selectBtn.setAttribute('aria-expanded', isExpanded ? 'true' : 'false');
      selectBtn.title = isActive ? `${col.name} (active save target)` : `Set ${col.name} as active collection`;
      selectBtn.appendChild(createSvgIcon('folder', 15));

      const nameSpan = document.createElement('span');
      nameSpan.className = 'h-col-card__name';
      nameSpan.textContent = col.name;
      selectBtn.appendChild(nameSpan);

      const countBadge = document.createElement('span');
      countBadge.className = 'h-col-card__badge tabular-nums';
      countBadge.textContent = String(colItems.length);
      selectBtn.appendChild(countBadge);

      selectBtn.addEventListener('click', () => {
        if (activeCollectionId === col.id && expandedCollectionIds.has(col.id)) {
          expandedCollectionIds.delete(col.id);
        } else {
          activeCollectionId = col.id;
          expandedCollectionIds.add(col.id);
          localStorage.setItem(ACTIVE_COLLECTION_KEY, activeCollectionId);
        }
        renderCollectionsDrawer();
      });

      const actionsWrap = document.createElement('div');
      actionsWrap.className = 'h-col-card__actions';

      const mdLink = document.createElement('a');
      mdLink.className = 'h-drawer__mini-btn';
      mdLink.href = `/api/export/${encodeURIComponent(col.id)}?type=collection&format=md`;
      mdLink.setAttribute('download', '');
      mdLink.setAttribute('aria-label', `Export ${col.name} as Markdown`);
      mdLink.title = 'Export Markdown';
      mdLink.textContent = 'MD';
      actionsWrap.appendChild(mdLink);

      const jsonLink = document.createElement('a');
      jsonLink.className = 'h-drawer__mini-btn';
      jsonLink.href = `/api/export/${encodeURIComponent(col.id)}?type=collection&format=json`;
      jsonLink.setAttribute('download', '');
      jsonLink.setAttribute('aria-label', `Export ${col.name} as JSON`);
      jsonLink.title = 'Export JSON';
      jsonLink.textContent = 'JSON';
      actionsWrap.appendChild(jsonLink);

      const renameBtn = document.createElement('button');
      renameBtn.type = 'button';
      renameBtn.className = 'h-col-card__icon-btn';
      renameBtn.setAttribute('aria-label', `Rename ${col.name}`);
      renameBtn.title = 'Rename';
      renameBtn.appendChild(createSvgIcon('edit', 13));
      renameBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        renamingCollectionId = col.id;
        renderCollectionsDrawer();
      });
      actionsWrap.appendChild(renameBtn);

      const delBtn = document.createElement('button');
      delBtn.type = 'button';
      delBtn.className = 'h-col-card__icon-btn h-col-card__icon-btn--danger';
      delBtn.setAttribute('aria-label', `Delete ${col.name}`);
      delBtn.title = 'Delete';
      delBtn.appendChild(createSvgIcon('trash', 13));
      delBtn.addEventListener('click', async (e) => {
        e.stopPropagation();
        try {
          await apiJsonRequest(`/api/collections/${encodeURIComponent(col.id)}`, 'DELETE');
          expandedCollectionIds.delete(col.id);
          if (activeCollectionId === col.id) {
            activeCollectionId = '';
            localStorage.removeItem(ACTIVE_COLLECTION_KEY);
          }
          showCollectionsFeedback('', false);
          await refreshCollectionsFromServer();
        } catch (err) {
          showCollectionsFeedback(err.message || 'Unable to delete collection.', true);
        }
      });
      actionsWrap.appendChild(delBtn);

      head.appendChild(selectBtn);
      head.appendChild(actionsWrap);
      card.appendChild(head);

      if (isExpanded) {
        const itemsList = document.createElement('div');
        itemsList.className = 'h-col-card__items';
        const itemsToRender = filterTerm ? matchingItems : colItems;
        if (itemsToRender.length === 0) {
          const empty = document.createElement('div');
          empty.className = 'h-col-card__empty';
          empty.textContent = filterTerm ? 'No matching tools' : 'No tools saved yet';
          itemsList.appendChild(empty);
        } else {
          itemsToRender.forEach(item => {
            const row = document.createElement('div');
            row.className = 'h-drawer__saved-row';

            const openBtn = document.createElement('button');
            openBtn.type = 'button';
            openBtn.className = 'h-drawer__item';
            const displayLabel = item.name || item.title || item.url;
            openBtn.title = displayLabel;
            openBtn.appendChild(createSvgIcon('bookmark', 14));
            const labelSpan = document.createElement('span');
            labelSpan.textContent = displayLabel;
            openBtn.appendChild(labelSpan);
            openBtn.addEventListener('click', () => {
              closeDrawer();
              if (isSafeHttpUrl(item.url)) {
                window.open(item.url, '_blank', 'noopener,noreferrer');
              }
            });

            const removeBtn = document.createElement('button');
            removeBtn.type = 'button';
            removeBtn.className = 'h-drawer__remove-btn';
            removeBtn.setAttribute('aria-label', `Remove ${displayLabel} from ${col.name}`);
            removeBtn.appendChild(createSvgIcon('close', 13));
            removeBtn.addEventListener('click', async (e) => {
              e.stopPropagation();
              try {
                await apiJsonRequest(
                  `/api/collections/${encodeURIComponent(col.id)}/items/${encodeURIComponent(item.id)}`,
                  'DELETE'
                );
                await refreshCollectionsFromServer();
              } catch (err) {
                showCollectionsFeedback(err.message || 'Unable to remove tool.', true);
              }
            });

            row.appendChild(openBtn);
            row.appendChild(removeBtn);
            itemsList.appendChild(row);
          });
        }
        card.appendChild(itemsList);
      }

      container.appendChild(card);
    });
  }

  function closeCollectionPicker(restoreFocus) {
    const picker = document.getElementById('collectionPicker');
    if (picker) {
      picker.classList.remove('open');
      picker.setAttribute('aria-hidden', 'true');
      picker.hidden = true;
    }
    const prevTrigger = pickerState.triggerEl;
    if (prevTrigger) {
      prevTrigger.setAttribute('aria-expanded', 'false');
    }
    pickerState.open = false;
    pickerState.toolMeta = null;
    pickerState.triggerEl = null;
    if (restoreFocus && prevTrigger && document.contains(prevTrigger)) {
      prevTrigger.focus();
    }
  }

  function positionCollectionPicker(triggerEl) {
    const picker = document.getElementById('collectionPicker');
    if (!picker || !triggerEl) return;
    const rect = triggerEl.getBoundingClientRect();
    const pickerWidth = Math.min(272, window.innerWidth - 24);
    picker.style.width = pickerWidth + 'px';
    let left = Math.max(12, Math.min(rect.right - pickerWidth, window.innerWidth - pickerWidth - 12));
    let top = rect.bottom + 8;
    const estimatedHeight = 250;
    if (top + estimatedHeight > window.innerHeight - 16 && rect.top > estimatedHeight + 16) {
      top = rect.top - estimatedHeight - 8;
    }
    picker.style.left = left + 'px';
    picker.style.top = Math.max(12, top) + 'px';
  }

  function renderCollectionPickerList() {
    const listEl = document.getElementById('collectionPickerList');
    const statusEl = document.getElementById('collectionPickerStatus');
    if (!listEl) return;
    listEl.textContent = '';
    if (statusEl) {
      statusEl.hidden = true;
      statusEl.textContent = '';
    }

    if (collectionsState.length === 0) {
      const empty = document.createElement('div');
      empty.className = 'h-col-picker__empty';
      empty.textContent = 'Create your first collection below.';
      listEl.appendChild(empty);
      return;
    }

    const currentTool = pickerState.toolMeta;
    collectionsState.forEach(col => {
      const saved = Boolean(currentTool && findItemInCollection(col, currentTool.url));
      const rowBtn = document.createElement('button');
      rowBtn.type = 'button';
      rowBtn.className = 'h-col-picker__item' + (saved ? ' saved' : '');
      rowBtn.setAttribute('aria-pressed', saved ? 'true' : 'false');

      const checkWrap = document.createElement('span');
      checkWrap.className = 'h-col-picker__check';
      checkWrap.appendChild(createSvgIcon('check', 12));

      const nameEl = document.createElement('span');
      nameEl.className = 'h-col-picker__name';
      nameEl.textContent = col.name;

      const cntEl = document.createElement('span');
      cntEl.className = 'h-col-picker__count tabular-nums';
      cntEl.textContent = String((col.items && col.items.length) || 0);

      rowBtn.appendChild(checkWrap);
      rowBtn.appendChild(nameEl);
      rowBtn.appendChild(cntEl);

      rowBtn.addEventListener('click', async () => {
        if (!currentTool) return;
        try {
          await toggleToolInSpecificCollection(col.id, currentTool);
          activeCollectionId = col.id;
          expandedCollectionIds.add(col.id);
          localStorage.setItem(ACTIVE_COLLECTION_KEY, col.id);
          renderCollectionsDrawer();
          renderCollectionPickerList();
        } catch (err) {
          if (statusEl) {
            statusEl.textContent = err.message || 'Failed to update collection.';
            statusEl.hidden = false;
          }
        }
      });

      listEl.appendChild(rowBtn);
    });
  }

  function openCollectionPicker(triggerEl, toolMeta) {
    const picker = document.getElementById('collectionPicker');
    if (!picker || !triggerEl || !toolMeta || !isSafeHttpUrl(toolMeta.url)) return;

    if (pickerState.open && pickerState.triggerEl === triggerEl) {
      closeCollectionPicker(false);
      return;
    }
    closeCollectionPicker(false);

    pickerState.open = true;
    pickerState.toolMeta = toolMeta;
    pickerState.triggerEl = triggerEl;
    triggerEl.setAttribute('aria-expanded', 'true');

    const titleEl = document.getElementById('collectionPickerTitle');
    if (titleEl) {
      titleEl.textContent = `Save "${(toolMeta.name || 'Tool').slice(0, 26)}"`;
    }

    renderCollectionPickerList();
    picker.hidden = false;
    picker.setAttribute('aria-hidden', 'false');
    positionCollectionPicker(triggerEl);
    requestAnimationFrame(() => picker.classList.add('open'));
  }

  function initBookmarks() {
    const canvas = document.querySelector('.h-canvas');
    if (canvas) {
      canvas.addEventListener('click', (e) => {
        const collectBtn = e.target.closest('.h-card__collect');
        if (collectBtn) {
          e.preventDefault();
          e.stopPropagation();
          const meta = extractToolPayloadFromButton(collectBtn);
          openCollectionPicker(collectBtn, meta);
          return;
        }
        const btn = e.target.closest('.h-card__bookmark');
        if (!btn) return;
        const meta = extractToolPayloadFromButton(btn);
        if (!isSafeHttpUrl(meta.url)) return;
        toggleBookmarkIntoActiveCollection(meta).catch(err => {
          showCollectionsFeedback(err.message || 'Unable to save tool.', true);
        });
      });
    }

    // Create collection inline form inside drawer
    const newColBtn = document.getElementById('newCollectionTrigger');
    const createForm = document.getElementById('createCollectionForm');
    const newColInput = document.getElementById('newCollectionInput');
    if (newColBtn && createForm && newColInput) {
      newColBtn.addEventListener('click', () => {
        const willOpen = createForm.hidden;
        createForm.hidden = !willOpen;
        newColBtn.setAttribute('aria-expanded', willOpen ? 'true' : 'false');
        if (willOpen) {
          newColInput.value = '';
          newColInput.focus();
        }
      });

      newColInput.addEventListener('keydown', (e) => {
        if (e.key === 'Escape') {
          e.preventDefault();
          e.stopPropagation();
          createForm.hidden = true;
          newColBtn.setAttribute('aria-expanded', 'false');
          newColBtn.focus();
        }
      });

      createForm.addEventListener('submit', async (e) => {
        e.preventDefault();
        const name = newColInput.value.trim();
        if (!name) return;
        try {
          const data = await apiJsonRequest('/api/collections', 'POST', { name });
          createForm.hidden = true;
          newColBtn.setAttribute('aria-expanded', 'false');
          newColInput.value = '';
          if (data.collection) {
            activeCollectionId = data.collection.id;
            expandedCollectionIds.add(activeCollectionId);
            localStorage.setItem(ACTIVE_COLLECTION_KEY, activeCollectionId);
          }
          showCollectionsFeedback('', false);
          await refreshCollectionsFromServer();
        } catch (err) {
          showCollectionsFeedback(err.message || 'Unable to create collection.', true);
        }
      });
    }

    // Collection picker events
    const pickerClose = document.getElementById('collectionPickerClose');
    const pickerCreateForm = document.getElementById('pickerCreateForm');
    const pickerInput = document.getElementById('pickerCollectionInput');
    const pickerStatus = document.getElementById('collectionPickerStatus');
    if (pickerClose) {
      pickerClose.addEventListener('click', () => closeCollectionPicker(true));
    }
    if (pickerCreateForm && pickerInput) {
      pickerCreateForm.addEventListener('submit', async (e) => {
        e.preventDefault();
        const name = pickerInput.value.trim();
        if (!name) return;
        try {
          const created = await apiJsonRequest('/api/collections', 'POST', { name });
          pickerInput.value = '';
          if (created.collection) {
            activeCollectionId = created.collection.id;
            expandedCollectionIds.add(activeCollectionId);
            localStorage.setItem(ACTIVE_COLLECTION_KEY, activeCollectionId);
            if (pickerState.toolMeta && isSafeHttpUrl(pickerState.toolMeta.url)) {
              await apiJsonRequest(
                `/api/collections/${encodeURIComponent(created.collection.id)}/items`,
                'POST',
                { item: pickerState.toolMeta }
              );
            }
          }
          await refreshCollectionsFromServer();
          renderCollectionPickerList();
        } catch (err) {
          if (pickerStatus) {
            pickerStatus.textContent = err.message || 'Unable to create collection.';
            pickerStatus.hidden = false;
          }
        }
      });
    }

    document.addEventListener('click', (e) => {
      if (!pickerState.open) return;
      const picker = document.getElementById('collectionPicker');
      if (picker && !picker.contains(e.target) && !e.target.closest('.h-card__collect')) {
        closeCollectionPicker(false);
      }
    });
    window.addEventListener('resize', () => {
      if (pickerState.open && pickerState.triggerEl) {
        positionCollectionPicker(pickerState.triggerEl);
      }
    });

    // Re-filter collections when drawer search changes
    const drawerSearch = document.querySelector('.h-drawer__search-input');
    if (drawerSearch) {
      drawerSearch.addEventListener('input', () => renderCollectionsDrawer());
    }

    // Close settings popover on session export click
    document.querySelectorAll('.h-settings-popover__export-btn').forEach(link => {
      link.addEventListener('click', () => closeSettingsPopover());
    });

    syncCardBookmarkButtons();
    syncExportControls();
    hydrateCollectionsAndMigrate();
  }

  /* ═══════════════════════════════════════════════════════════
     ENGINE SELECTOR (Heravia Fast / Deep Discovery)
     ═══════════════════════════════════════════════════════════ */
  function applyFilterAndCategoryState(nextFilters, nextCategory) {
    activeFilters = new Set(normalizeFilterList(nextFilters));
    activeCategory = normalizeCategoryValue(nextCategory);

    document.querySelectorAll('.h-filter-sheet__option').forEach(opt => {
      const isActive = activeFilters.has(opt.dataset.filter || '');
      opt.classList.toggle('active', isActive);
      opt.setAttribute('aria-checked', isActive ? 'true' : 'false');
    });

    document.querySelectorAll('.h-filter-cat').forEach(btn => {
      const matched = (btn.dataset.category || '') === activeCategory;
      btn.classList.toggle('active', matched);
      btn.setAttribute('aria-pressed', matched ? 'true' : 'false');
    });

    syncHiddenFilterInputs();
    renderFilterPills();
    updateFilterTrigger();
  }

  function applyControlState(nextState, options) {
    const opts = options || {};
    const state = nextState || {};
    if (Object.prototype.hasOwnProperty.call(state, 'filters') || Object.prototype.hasOwnProperty.call(state, 'category')) {
      applyFilterAndCategoryState(state.filters, state.category);
    }
    if (setEngineController && ALLOWED_ENGINES.includes(state.engine)) {
      setEngineController(state.engine, { persist: opts.persistEngine !== false });
    }
    if (opts.syncComposer !== false && Object.prototype.hasOwnProperty.call(state, 'q')) {
      const textarea = document.getElementById('composerInput');
      if (textarea) {
        textarea.value = sanitizeQueryText(state.q || '');
        resizeComposer();
        updateSubmitState();
      }
    }
  }

  function restoreLandingView() {
    const content = document.querySelector('.h-canvas__content');
    if (!content) return;
    const stream = content.querySelector('.h-stream');
    if (stream) stream.remove();
    if (!content.querySelector('.h-landing')) {
      if (cachedLandingNode) {
        content.appendChild(cachedLandingNode.cloneNode(true));
      } else {
        const landing = document.createElement('section');
        landing.className = 'h-landing';
        landing.setAttribute('aria-label', 'Start a discovery');

        const title = document.createElement('h1');
        title.className = 'h-landing__title';
        title.textContent = 'What do you want to discover?';
        landing.appendChild(title);

        const sub = document.createElement('p');
        sub.className = 'h-landing__subtitle';
        sub.textContent = 'Describe a task, stack, or constraint. Heravia searches the web and compares real tools for you.';
        landing.appendChild(sub);

        const chipsWrap = document.createElement('div');
        chipsWrap.className = 'h-landing__chips';
        [
          'Free AI coding assistants',
          'Open-source vector databases',
          'Best API testing tools',
          'No-code workflow automation',
        ].forEach(label => {
          const chip = document.createElement('button');
          chip.type = 'button';
          chip.className = 'h-chip';
          chip.textContent = label;
          chipsWrap.appendChild(chip);
        });
        landing.appendChild(chipsWrap);
        content.appendChild(landing);
      }
      initChips();
    }
    activeDiscoveryQuery = '';
    hasSessionTurns = false;
    syncExportControls();
    clearCompareSelection(false);
    const textarea = document.getElementById('composerInput');
    if (textarea) {
      textarea.placeholder = 'Ask for an AI tool, API, or workflow…';
    }
  }

  function initEngine(initialEngineOverride, engineOpts) {
    const opts = engineOpts || {};
    const engineInput = document.getElementById('engineInput');
    const savedEngine = localStorage.getItem(ENGINE_KEY);
    const fallbackSaved = ALLOWED_ENGINES.includes(savedEngine)
      ? savedEngine
      : normalizeEngineValue(engineInput && engineInput.value, 'fast');
    const activeInitial = ALLOWED_ENGINES.includes(initialEngineOverride)
      ? initialEngineOverride
      : fallbackSaved;

    function setEngine(eng, setOpts) {
      const norm = normalizeEngineValue(eng, 'fast');
      const innerOpts = setOpts || {};
      if (engineInput) engineInput.value = norm;
      if (innerOpts.persist !== false) {
        localStorage.setItem(ENGINE_KEY, norm);
      }
      document.querySelectorAll('[data-engine]').forEach(opt => {
        const active = opt.dataset.engine === norm;
        opt.classList.toggle('active', active);
        opt.setAttribute('aria-pressed', active ? 'true' : 'false');
      });
    }

    setEngineController = setEngine;
    setEngine(activeInitial, { persist: opts.persistInitial === true });

    document.querySelectorAll('[data-engine]').forEach(opt => {
      opt.addEventListener('click', () => {
        setEngine(opt.dataset.engine || 'fast', { persist: true });
        syncUrlState('replace');
      });
    });
  }

  /* ═══════════════════════════════════════════════════════════
     SETTINGS POPOVER
     ═══════════════════════════════════════════════════════════ */
  function positionSettingsPopover() {
    const trigger = document.getElementById('profileTrigger');
    const popover = document.getElementById('settingsPopover');
    if (!trigger || !popover) return;
    const rect = trigger.getBoundingClientRect();
    popover.style.top = (rect.bottom + 8) + 'px';
    popover.style.right = Math.max(12, window.innerWidth - rect.right) + 'px';
  }

  function closeSettingsPopover() {
    const trigger = document.getElementById('profileTrigger');
    const popover = document.getElementById('settingsPopover');
    if (popover) {
      popover.classList.remove('open');
      popover.setAttribute('aria-hidden', 'true');
    }
    if (trigger) trigger.setAttribute('aria-expanded', 'false');
  }

  function initSettingsPopover() {
    const trigger = document.getElementById('profileTrigger');
    const popover = document.getElementById('settingsPopover');
    if (!trigger || !popover) return;

    trigger.addEventListener('click', (e) => {
      e.stopPropagation();
      closeFilterSheet();
      const willOpen = !popover.classList.contains('open');
      if (willOpen) {
        positionSettingsPopover();
        popover.classList.add('open');
        popover.setAttribute('aria-hidden', 'false');
        trigger.setAttribute('aria-expanded', 'true');
      } else {
        closeSettingsPopover();
      }
    });

    window.addEventListener('resize', () => {
      if (popover.classList.contains('open')) positionSettingsPopover();
    });

    document.addEventListener('click', (e) => {
      if (popover.classList.contains('open') && !popover.contains(e.target) && !trigger.contains(e.target)) {
        closeSettingsPopover();
      }
    });
  }

  /* ═══════════════════════════════════════════════════════════
     NEW DISCOVERY
     ═══════════════════════════════════════════════════════════ */
  function initNewDiscovery() {
    document.querySelectorAll('[data-action="new-discovery"]').forEach(btn => {
      btn.addEventListener('click', () => {
        closeDrawer();
        window.location.href = '/?new=1';
      });
    });
  }

  /* ═══════════════════════════════════════════════════════════
     KEYBOARD SHORTCUTS
     ═══════════════════════════════════════════════════════════ */
  function initKeyboard() {
    document.addEventListener('keydown', (e) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        if (isDrawerOpen()) closeDrawer();
        else openDrawer();
        return;
      }

      if (e.key === 'Escape') {
        if (detourState.open) {
          closeDetourModal(true);
          return;
        }
        if (pickerState.open) {
          closeCollectionPicker(true);
          return;
        }
        if (isDrawerOpen()) {
          if (renamingCollectionId) {
            renamingCollectionId = '';
            renderCollectionsDrawer();
            return;
          }
          const createForm = document.getElementById('createCollectionForm');
          if (createForm && !createForm.hidden) {
            createForm.hidden = true;
            const trigger = document.getElementById('newCollectionTrigger');
            if (trigger) {
              trigger.setAttribute('aria-expanded', 'false');
              trigger.focus();
            }
            return;
          }
          closeDrawer();
          return;
        }
        const sheet = document.getElementById('filterSheet');
        if (sheet && sheet.classList.contains('open')) {
          closeFilterSheet();
          return;
        }
        const pop = document.getElementById('settingsPopover');
        if (pop && pop.classList.contains('open')) {
          closeSettingsPopover();
          return;
        }
        if (isCompareStripOpen()) {
          closeCompareStrip(true);
          return;
        }
        abortActiveDiscovery();
      }
    });
  }

  /* ═══════════════════════════════════════════════════════════
     INIT
     ═══════════════════════════════════════════════════════════ */
  document.addEventListener('DOMContentLoaded', () => {
    applyTheme(getPreferredTheme());
    applyGraphics(localStorage.getItem(GRAPHICS_KEY) === 'minimal' ? 'minimal' : 'full');

    const landingEl = document.querySelector('.h-landing');
    if (landingEl) {
      cachedLandingNode = landingEl.cloneNode(true);
    }

    const initialHydrated = getInitialHydratedState();
    const initialUrl = parseUrlSearchState(window.location.search);
    const savedEngine = localStorage.getItem(ENGINE_KEY);
    const savedValidEngine = ALLOWED_ENGINES.includes(savedEngine) ? savedEngine : null;

    let initialEngine = 'fast';
    if (initialUrl.explicitEngine && initialUrl.engine) {
      initialEngine = initialUrl.engine;
    } else if (initialHydrated.hasHydratedResults) {
      initialEngine = initialHydrated.engine;
    } else if (savedValidEngine) {
      initialEngine = savedValidEngine;
    } else {
      initialEngine = initialHydrated.engine || 'fast';
    }

    initDrawer();
    initComposer();
    initFilterSheet();
    initChips();
    initBookmarks();
    initCompareAndFollowups();
    initEngine(initialEngine, { persistInitial: false });
    initSettingsPopover();
    initNewDiscovery();
    initKeyboard();

    activeDiscoveryQuery = initialHydrated.q || '';
    activeSessionId = initialHydrated.sid || '';
    hasSessionTurns = Boolean(document.querySelector('.h-stream .h-turn'));
    syncExportControls();

    // Hydrate SSR recovery containers cleanly in WeakMap
    document.querySelectorAll('.h-empty[data-recovery], .h-error-banner[data-recovery]').forEach(el => {
      getRecoveryMetadata(el);
    });

    // Normalize malformed query params via replaceState on initial load without triggering duplicate fetch
    const seedSnapshot = {
      q: activeDiscoveryQuery,
      engine: activeDiscoveryQuery
        ? initialEngine
        : (initialUrl.explicitEngine && initialUrl.engine ? initialUrl.engine : 'fast'),
      filters: normalizeFilterList(Array.from(activeFilters)),
      category: normalizeCategoryValue(activeCategory),
    };
    if (initialUrl.hadMalformedParams) {
      syncUrlState('replace', seedSnapshot);
    } else if (window.history && typeof window.history.replaceState === 'function') {
      window.history.replaceState(seedSnapshot, '', window.location.pathname + window.location.search);
    }

    window.addEventListener('popstate', (e) => {
      abortActiveDiscovery();
      const rawState = e.state && typeof e.state === 'object'
        ? e.state
        : parseUrlSearchState(window.location.search);
      const cleanState = {
        q: sanitizeQueryText(rawState.q || ''),
        engine: ALLOWED_ENGINES.includes(rawState.engine)
          ? rawState.engine
          : normalizeEngineValue(localStorage.getItem(ENGINE_KEY), 'fast'),
        filters: normalizeFilterList(rawState.filters),
        category: normalizeCategoryValue(rawState.category),
      };

      applyControlState(cleanState, { persistEngine: false, syncComposer: !cleanState.q });
      if (cleanState.q) {
        if (typeof window.fetch === 'function' && typeof window.ReadableStream === 'function') {
          startAsyncDiscovery(cleanState.q, {
            engine: cleanState.engine,
            filters: cleanState.filters,
            category: cleanState.category,
            skipPushState: true,
          });
        }
      } else {
        restoreLandingView();
      }
    });

    document.querySelectorAll('[data-action="toggle-theme"]').forEach(btn => {
      btn.addEventListener('click', toggleTheme);
    });
    document.querySelectorAll('[data-action="toggle-graphics"]').forEach(btn => {
      btn.addEventListener('click', toggleGraphics);
    });

    // Scroll latest discovery turn into view cleanly when active
    const turns = document.querySelectorAll('.h-turn');
    if (turns.length > 1) {
      turns[turns.length - 1].scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  });
})();
