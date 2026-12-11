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
    root.classList.add('h-theme-transition');
    if (themeTransitionTimer) clearTimeout(themeTransitionTimer);
    themeTransitionTimer = setTimeout(() => {
      root.classList.remove('h-theme-transition');
      themeTransitionTimer = null;
    }, 360);

    const current = root.getAttribute('data-theme') || 'dark';
    applyTheme(current === 'dark' ? 'light' : 'dark');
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

    // Session selection loads that query and closes drawer
    document.querySelectorAll('.h-drawer__item[data-query]').forEach(item => {
      item.addEventListener('click', () => {
        const query = item.dataset.query;
        if (!query) return;
        const engineInput = document.getElementById('engineInput');
        const engine = engineInput ? engineInput.value : 'fast';
        closeDrawer();
        window.location.href = '/?q=' + encodeURIComponent(query) + '&engine=' + encodeURIComponent(engine);
      });
    });
  }

  /* ═══════════════════════════════════════════════════════════
     FLOATING COMPOSER
     ═══════════════════════════════════════════════════════════ */
  function resizeComposer() {
    const textarea = document.getElementById('composerInput');
    if (!textarea) return;
    textarea.style.height = 'auto';
    const nextHeight = Math.min(textarea.scrollHeight, 150);
    textarea.style.height = nextHeight + 'px';
    textarea.style.overflowY = textarea.scrollHeight > 150 ? 'auto' : 'hidden';
    const sheet = document.getElementById('filterSheet');
    if (sheet && sheet.classList.contains('open')) {
      positionFilterSheet();
    }
  }

  function updateSubmitState() {
    const textarea = document.getElementById('composerInput');
    const submitBtn = document.getElementById('submitBtn');
    if (textarea && submitBtn) {
      submitBtn.disabled = !textarea.value.trim();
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
      form.addEventListener('submit', () => {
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
      });

      container.appendChild(pill);
    }

    const sheet = document.getElementById('filterSheet');
    if (sheet && sheet.classList.contains('open')) {
      positionFilterSheet();
    }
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
     BOOKMARKS / SAVED COLLECTIONS
     ═══════════════════════════════════════════════════════════ */
  const BOOKMARKS_KEY = 'heravia-bookmarks';

  function getBookmarks() {
    try { return JSON.parse(localStorage.getItem(BOOKMARKS_KEY) || '[]'); }
    catch { return []; }
  }

  function saveBookmarks(bookmarks) {
    localStorage.setItem(BOOKMARKS_KEY, JSON.stringify(bookmarks));
  }

  function syncCardBookmarkButtons() {
    const bookmarks = getBookmarks();
    document.querySelectorAll('.h-card__bookmark').forEach(btn => {
      const saved = bookmarks.some(b => b.url === btn.dataset.url);
      btn.classList.toggle('bookmarked', saved);
      btn.setAttribute('aria-pressed', saved ? 'true' : 'false');
      btn.setAttribute('aria-label', saved ? `Remove ${btn.dataset.title} from saved tools` : `Bookmark ${btn.dataset.title}`);
    });
  }

  function initBookmarks() {
    document.querySelectorAll('.h-card__bookmark').forEach(btn => {
      btn.addEventListener('click', () => {
        const url = btn.dataset.url;
        const title = btn.dataset.title;
        let bookmarks = getBookmarks();
        const idx = bookmarks.findIndex(b => b.url === url);
        if (idx > -1) {
          bookmarks.splice(idx, 1);
        } else {
          bookmarks.unshift({ url, title, savedAt: Date.now() });
        }
        saveBookmarks(bookmarks);
        syncCardBookmarkButtons();
        renderDrawerSaved();
      });
    });

    syncCardBookmarkButtons();
    renderDrawerSaved();
  }

  function renderDrawerSaved() {
    const container = document.getElementById('drawerSaved');
    const countEl = document.getElementById('savedCount');
    if (!container) return;
    const bookmarks = getBookmarks();
    if (countEl) countEl.textContent = bookmarks.length ? String(bookmarks.length) : '';

    container.innerHTML = '';
    if (bookmarks.length === 0) {
      const empty = document.createElement('div');
      empty.className = 'h-drawer__empty';
      empty.textContent = 'No saved tools yet';
      container.appendChild(empty);
      return;
    }

    bookmarks.slice(0, 12).forEach(b => {
      const row = document.createElement('div');
      row.className = 'h-drawer__saved-row';

      const openBtn = document.createElement('button');
      openBtn.type = 'button';
      openBtn.className = 'h-drawer__item';
      openBtn.title = b.title;
      openBtn.innerHTML = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M19 21l-7-5-7 5V5a2 2 0 012-2h10a2 2 0 012 2z"/></svg>';

      const label = document.createElement('span');
      label.textContent = b.title;
      openBtn.appendChild(label);
      openBtn.addEventListener('click', () => {
        closeDrawer();
        window.open(b.url, '_blank', 'noopener,noreferrer');
      });

      const removeBtn = document.createElement('button');
      removeBtn.type = 'button';
      removeBtn.className = 'h-drawer__remove-btn';
      removeBtn.setAttribute('aria-label', `Remove ${b.title}`);
      removeBtn.innerHTML = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>';
      removeBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        const updated = getBookmarks().filter(item => item.url !== b.url);
        saveBookmarks(updated);
        syncCardBookmarkButtons();
        renderDrawerSaved();
      });

      row.appendChild(openBtn);
      row.appendChild(removeBtn);
      container.appendChild(row);
    });
  }

  /* ═══════════════════════════════════════════════════════════
     ENGINE SELECTOR (Heravia Fast / Deep Discovery)
     ═══════════════════════════════════════════════════════════ */
  function initEngine() {
    const engineInput = document.getElementById('engineInput');
    const savedEngine = localStorage.getItem(ENGINE_KEY);
    const activeInitial = savedEngine === 'deep' || savedEngine === 'fast'
      ? savedEngine
      : (engineInput && engineInput.value) || 'fast';

    function setEngine(eng) {
      if (engineInput) engineInput.value = eng;
      localStorage.setItem(ENGINE_KEY, eng);
      document.querySelectorAll('[data-engine]').forEach(opt => {
        const active = opt.dataset.engine === eng;
        opt.classList.toggle('active', active);
        opt.setAttribute('aria-pressed', active ? 'true' : 'false');
      });
    }

    setEngine(activeInitial);

    document.querySelectorAll('[data-engine]').forEach(opt => {
      opt.addEventListener('click', () => {
        setEngine(opt.dataset.engine || 'fast');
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
        if (isDrawerOpen()) {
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
        }
      }
    });
  }

  /* ═══════════════════════════════════════════════════════════
     INIT
     ═══════════════════════════════════════════════════════════ */
  document.addEventListener('DOMContentLoaded', () => {
    applyTheme(getPreferredTheme());
    applyGraphics(localStorage.getItem(GRAPHICS_KEY) === 'minimal' ? 'minimal' : 'full');

    initDrawer();
    initComposer();
    initFilterSheet();
    initChips();
    initBookmarks();
    initEngine();
    initSettingsPopover();
    initNewDiscovery();
    initKeyboard();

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
