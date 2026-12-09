(function () {
  var allNotes = window.VAULT_NOTES || [];
  var visibleNotes = allNotes.filter(function (n) { return !n.unlisted; });
  var root = document.documentElement;
  var siteRootUrl = new URL(root.dataset.siteRoot || './', window.location.href);
  var isHttp = window.location.protocol === 'http:' || window.location.protocol === 'https:';

  var KATEX_CSS_URL = 'https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.css';
  var KATEX_CSS_SRI = 'sha384-nB0miv6/jRmo5UMMR1wu3Gz6NLsoTkbqJghGIsx//Rlm+ZU03BU6SQNC66uf4l5+';
  var KATEX_JS_URL = 'https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.js';
  var KATEX_JS_SRI = 'sha384-7zkQWkzuo3B5mTepMUcHkMB5jZaolc2xDwL6VFqjFALcbeS9Ggm/Yr2r3Dy4lfFg';
  var KATEX_AUTORENDER_URL = 'https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/contrib/auto-render.min.js';
  var KATEX_AUTORENDER_SRI = 'sha384-43gviWU0YVjaDtb/GhzOouOXtZMP/7XUzwPTstBeZFe/+rCMvRwr4yROQP43s0Xk';

  var layout = document.getElementById('layout');
  var homeShell = document.getElementById('home-shell');
  var postShell = document.getElementById('post-shell');
  var articleEl = document.getElementById('standalone-article');
  var tocEl = document.getElementById('article-toc');
  var tabs = document.querySelectorAll('[data-tab]');
  var views = document.querySelectorAll('.view');
  var homeReset = document.getElementById('home-reset');
  var latestClause = document.getElementById('latest-note-clause');
  var latestLink = document.getElementById('latest-note-link');
  var tagBtns = document.querySelectorAll('[data-tag]');
  var listEl = document.getElementById('post-list');
  var collageImg = document.querySelector('#main-collage img');

  if (collageImg && !collageImg.complete) {
    collageImg.classList.add('is-decoding');
    var revealCollage = function () { collageImg.classList.remove('is-decoding'); };
    if (collageImg.decode) {
      collageImg.decode().then(revealCollage, revealCollage);
    } else {
      collageImg.addEventListener('load', revealCollage, { once: true });
      collageImg.addEventListener('error', revealCollage, { once: true });
    }
  }

  var activeTab = 'home';
  var activeTag = null;
  var currentSlug = root.dataset.initialPost || null;
  var currentDepth = (history.state && typeof history.state.depth === 'number') ? history.state.depth : 0;
  var vtSeq = 0;
  var katexLoading = null;

  function formatShortDate(dateStr) {
    if (!dateStr) return '';
    var parts = String(dateStr).trim().split('-');
    return parts.length >= 2 ? (parts[0] + '·' + parts[1]) : String(dateStr);
  }

  function resolveFromRoot(relPath) {
    if (!relPath) return relPath;
    if (/^(https?:|mailto:|data:|#)/.test(relPath)) return relPath;
    return new URL(relPath, siteRootUrl).href;
  }

  function postHref(slug) {
    return resolveFromRoot(isHttp ? ('posts/' + slug + '/') : ('posts/' + slug + '/index.html'));
  }

  function rawMdHref(slug) {
    return resolveFromRoot('posts/' + slug + '.md');
  }

  function rewriteRelativeUrls(htmlStr) {
    return htmlStr.replace(/\b(src|href)="([^"]+)"/g, function (full, attr, val) {
      if (/^(https?:|mailto:|data:|#)/.test(val)) return full;
      if (attr === 'href' && /^posts\/([a-z0-9-]+)\/$/.test(val)) {
        var m = val.match(/^posts\/([a-z0-9-]+)\/$/);
        return 'href="' + postHref(m[1]) + '"';
      }
      return attr + '="' + resolveFromRoot(val) + '"';
    });
  }

  function clearMorphTargets() {
    document.querySelectorAll('.is-morph-target').forEach(function (el) {
      el.classList.remove('is-morph-target');
    });
  }

  function runMorph(updateFn) {
    var reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (document.startViewTransition && !reduce) {
      var seq = ++vtSeq;
      root.classList.add('vt-active');
      var vt = document.startViewTransition(function () {
        updateFn();
      });
      vt.finished.finally(function () {
        if (seq === vtSeq) {
          root.classList.remove('vt-active');
          clearMorphTargets();
        }
      });
    } else {
      updateFn();
      clearMorphTargets();
    }
  }

  function ensureMathRendered(container) {
    if (!container) return;
    if (!container.querySelector('.math-block, .math-inline')) return;

    function doRender() {
      if (!window.renderMathInElement) return;
      window.renderMathInElement(container, {
        delimiters: [
          { left: '$$', right: '$$', display: true },
          { left: '$', right: '$', display: false }
        ],
        throwOnError: false
      });
    }

    if (window.renderMathInElement) {
      doRender();
      return;
    }

    // If static <script defer> tags are already in <head>, wait for DOMContentLoaded / load
    var existingScript = document.querySelector('script[src*="auto-render.min.js"]');
    if (existingScript && !katexLoading) {
      if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', doRender, { once: true });
      }
      window.addEventListener('load', doRender, { once: true });
      return;
    }

    if (!katexLoading) {
      katexLoading = new Promise(function (resolve) {
        if (!document.querySelector('link[data-katex-css]')) {
          var link = document.createElement('link');
          link.rel = 'stylesheet';
          link.href = KATEX_CSS_URL;
          link.integrity = KATEX_CSS_SRI;
          link.crossOrigin = 'anonymous';
          link.setAttribute('data-katex-css', '1');
          document.head.appendChild(link);
        }
        var s1 = document.createElement('script');
        s1.src = KATEX_JS_URL;
        s1.integrity = KATEX_JS_SRI;
        s1.crossOrigin = 'anonymous';
        s1.onload = function () {
          var s2 = document.createElement('script');
          s2.src = KATEX_AUTORENDER_URL;
          s2.integrity = KATEX_AUTORENDER_SRI;
          s2.crossOrigin = 'anonymous';
          s2.onload = resolve;
          document.head.appendChild(s2);
        };
        document.head.appendChild(s1);
      });
    }
    katexLoading.then(doRender);
  }

  // Pick newest listed non-showcase note for Home intro; hide clause cleanly if 0 posts exist
  var editorialNotes = visibleNotes.filter(function (n) { return !n.showcase; });
  var latestEditorial = editorialNotes[0] || null;
  if (latestClause) {
    if (latestEditorial && latestLink) {
      latestClause.hidden = false;
      latestLink.textContent = latestEditorial.title.toLowerCase();
      latestLink.href = postHref(latestEditorial.slug);
      latestLink.addEventListener('click', function (e) {
        if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
        e.preventDefault();
        openNote(latestEditorial.slug, null, true, false);
      });
    } else {
      latestClause.hidden = true;
    }
  }

  function renderHeroVisual(note) {
    if (note.collage) {
      var dims = note.collage_dims;
      var dimAttr = (dims && dims.length === 2) ? (' width="' + dims[0] + '" height="' + dims[1] + '"') : '';
      return '<figure class="post-hero"><img src="' + resolveFromRoot(note.collage) + '" alt=""' + dimAttr + '></figure>';
    }
    if (note.demo === 'elf') {
      return (
        '<figure class="post-demo" aria-label="ELF header diff demo">' +
          '<div class="demo-bar"><span>binfmt_elf.c vs readelf</span><span>x86_64</span></div>' +
          '<pre><code>00000000: <mark>7f45 4c46</mark> 0201 0100 0000 0000  .ELF........\n' +
          '00000020: 4000 0000 0000 0000 <del>ffff ffff</del>  @.......e_shoff\n' +
          '$ readelf -h ./sample   →  error: section table out of bounds\n' +
          '$ ./sample              →  execve() ok (pid 4182)</code></pre>' +
        '</figure>'
      );
    }
    return '';
  }

  function renderList() {
    tagBtns.forEach(function (b) {
      var selected = b.dataset.tag === activeTag;
      b.classList.toggle('is-selected', selected);
      b.setAttribute('aria-pressed', selected ? 'true' : 'false');
    });
    var filtered = visibleNotes.filter(function (n) {
      return !activeTag || (n.tags || []).indexOf(activeTag) !== -1;
    });
    if (!filtered.length) {
      var msg = visibleNotes.length === 0
        ? 'no posts yet.'
        : ('no posts tagged #' + activeTag + ' yet.');
      listEl.innerHTML = '<li class="post-empty">' + msg + '</li>';
      return;
    }
    listEl.innerHTML = filtered.map(function (n) {
      return (
        '<li>' +
          '<span class="post-date">' + (n.date_short || formatShortDate(n.date)) + '</span>' +
          '<a href="' + postHref(n.slug) + '" data-open-note="' + n.slug + '">' + n.title + '</a>' +
          '<span class="post-read">' + (n.read || '') + '</span>' +
        '</li>'
      );
    }).join('');
  }

  tagBtns.forEach(function (b) {
    b.addEventListener('click', function () {
      var t = b.dataset.tag;
      activeTag = activeTag === t ? null : t;
      runMorph(function () {
        renderList();
      });
    });
  });

  function pushUrl(stateObj, urlStr) {
    currentDepth += 1;
    var nextState = Object.assign({}, stateObj, { depth: currentDepth });
    try {
      history.pushState(nextState, '', urlStr);
    } catch (_) {
      currentDepth -= 1;
      if (stateObj.view === 'post') {
        window.location.hash = stateObj.slug;
      } else {
        window.location.hash = stateObj.tab === 'home' ? '' : ('view-' + stateObj.tab);
      }
    }
  }

  function buildArticleMarkup(note, morphTitle) {
    var footnotesHtml = (note.footnotes && note.footnotes.length)
      ? '<section class="end-footnotes" aria-label="Footnotes"><ol>' + note.footnotes.join('') + '</ol></section>'
      : '';
    var bottomTagsHtml = (note.tags || []).map(function (t) {
      return '<button type="button" class="bottom-tag" data-jump-tag="' + t + '">#' + t + '</button>';
    }).join('');
    var relatedHtml = (note.related && note.related.length)
      ? '<aside class="also-like">' +
          '<div class="also-title">you might also like</div>' +
          '<ul>' +
            note.related.map(function (r) {
              return (
                '<li>' +
                  '<span class="post-date">' + (r.date_short || formatShortDate(r.date)) + '</span>' +
                  '<a href="' + postHref(r.slug) + '" data-open-note="' + r.slug + '">' + r.title + '</a>' +
                  '<span class="post-read">' + (r.read || '') + '</span>' +
                '</li>'
              );
            }).join('') +
          '</ul>' +
        '</aside>'
      : '';

    var metaParts = [note.date_long, note.read_long].filter(Boolean);
    var metaHtml = metaParts.length
      ? '<div class="post-meta">' + metaParts.join(' &nbsp;·&nbsp; ') + '</div>'
      : '';

    return (
      '<header class="article-head">' +
        '<h1' + (morphTitle ? ' class="is-morph-target"' : '') + '>' + note.title + '</h1>' +
        metaHtml +
      '</header>' +
      renderHeroVisual(note) +
      '<div class="post-body">' + rewriteRelativeUrls(note.html) + '</div>' +
      footnotesHtml +
      '<div class="bottom-meta-row">' +
        (bottomTagsHtml ? '<div class="bottom-tags">' + bottomTagsHtml + '</div>' : '') +
        '<a class="raw-link" href="' + rawMdHref(note.slug) + '" target="_blank" rel="noopener">[raw]</a>' +
      '</div>' +
      '<p class="post-feedback">Questions or feedback? Reach out at <a href="mailto:fr.cech@proton.me">fr.cech@proton.me</a>.</p>' +
      relatedHtml
    );
  }

  function populateToc(note) {
    if (note.toc && note.toc.length) {
      tocEl.innerHTML =
        '<div class="toc-sticky">' +
          '<div class="toc-label">contents</div>' +
          '<ul>' +
            note.toc.map(function (h) {
              return '<li><a href="#' + h.id + '" data-toc-jump="' + h.id + '">' + h.text.toLowerCase() + '</a></li>';
            }).join('') +
          '</ul>' +
        '</div>';
    } else {
      tocEl.innerHTML = '';
    }
  }

  function focusTargetWithoutJump(el) {
    if (!el) return;
    if (!el.hasAttribute('tabindex')) {
      el.setAttribute('tabindex', '-1');
    }
    el.focus({ preventScroll: true });
  }

  function cleanupCustomPostAssets(prevSlug) {
    if (prevSlug) {
      document.dispatchEvent(new CustomEvent('post:unmount', { detail: { slug: prevSlug } }));
    }
    document.querySelectorAll('[data-dynamic-post-style], [data-dynamic-post-script]').forEach(function (el) {
      el.remove();
    });
  }

  function hydrateCustomPost(container, note) {
    if (!container || !note) return;

    if (note.style && !document.querySelector('link[data-post-style="' + note.slug + '"]')) {
      var styleLink = document.createElement('link');
      styleLink.rel = 'stylesheet';
      styleLink.href = resolveFromRoot(note.style);
      styleLink.setAttribute('data-dynamic-post-style', note.slug);
      document.head.appendChild(styleLink);
    }

    // Execute any inline <script> blocks embedded via ```html raw
    container.querySelectorAll('script').forEach(function (oldScript) {
      var fresh = document.createElement('script');
      Array.prototype.forEach.call(oldScript.attributes, function (attr) {
        fresh.setAttribute(attr.name, attr.value);
      });
      fresh.textContent = oldScript.textContent;
      oldScript.parentNode.replaceChild(fresh, oldScript);
    });

    var fireMount = function () {
      document.dispatchEvent(new CustomEvent('post:mount', { detail: { slug: note.slug, container: container } }));
    };

    if (note.script) {
      var ext = document.createElement('script');
      ext.src = resolveFromRoot(note.script);
      ext.setAttribute('data-dynamic-post-script', note.slug);
      ext.onload = fireMount;
      document.body.appendChild(ext);
    } else {
      fireMount();
    }
  }

  function openNote(slug, sourceLinkEl, shouldPush, instant) {
    var note = allNotes.find(function (n) { return n.slug === slug; });
    if (!note) return;

    clearMorphTargets();
    // Avoid applying inline-block morph class to inline mid-paragraph wikilinks
    var morphTitle = Boolean(sourceLinkEl && !sourceLinkEl.classList.contains('wikilink') && !instant);
    if (morphTitle) {
      sourceLinkEl.classList.add('is-morph-target');
    }

    if (shouldPush) {
      var targetUrl = isHttp
        ? new URL('posts/' + slug + '/', siteRootUrl).href
        : ('#' + slug);
      pushUrl({ view: 'post', slug: slug }, targetUrl);
    }

    var applyDom = function () {
      var prevSlug = currentSlug;
      cleanupCustomPostAssets(prevSlug);
      currentSlug = slug;
      document.title = note.title + ' · Franta Čech';
      populateToc(note);
      if (sourceLinkEl) sourceLinkEl.classList.remove('is-morph-target');
      articleEl.innerHTML = buildArticleMarkup(note, morphTitle);
      homeShell.hidden = true;
      postShell.hidden = false;
      layout.classList.add('in-post');

      var hashId = (!shouldPush && window.location.hash) ? window.location.hash.slice(1) : '';
      var anchorTarget = hashId ? document.getElementById(hashId) : null;
      if (anchorTarget && postShell.contains(anchorTarget)) {
        anchorTarget.scrollIntoView({ behavior: 'instant', block: 'start' });
      } else {
        window.scrollTo({ top: 0, behavior: 'instant' });
      }
      ensureMathRendered(articleEl);
      hydrateCustomPost(articleEl, note);
    };

    if (instant) {
      applyDom();
    } else {
      runMorph(applyDom);
    }
  }

  function exitPost(targetTab, shouldPush, instant) {
    clearMorphTargets();
    var targetRowLink = (targetTab === 'posts' && currentSlug)
      ? listEl.querySelector('[data-open-note="' + currentSlug + '"]')
      : null;
    var currentH1 = articleEl.querySelector('.article-head h1');
    var morphBack = Boolean(!instant && targetRowLink && currentH1 && window.scrollY < 260);

    if (morphBack) {
      currentH1.classList.add('is-morph-target');
    }

    if (shouldPush) {
      var hashSuffix = targetTab === 'home' ? '' : ('#view-' + targetTab);
      var targetUrl = isHttp
        ? (siteRootUrl.href + hashSuffix)
        : (hashSuffix || window.location.pathname);
      pushUrl({ view: 'tab', tab: targetTab }, targetUrl);
    }

    var applyDom = function () {
      if (currentH1) currentH1.classList.remove('is-morph-target');
      cleanupCustomPostAssets(currentSlug);
      currentSlug = null;
      document.title = 'Franta Čech';
      postShell.hidden = true;
      homeShell.hidden = false;
      layout.classList.remove('in-post');
      applyTabState(targetTab);
      if (morphBack) {
        targetRowLink.classList.add('is-morph-target');
      }
      window.scrollTo({ top: 0, behavior: 'instant' });
    };

    if (instant) {
      applyDom();
    } else {
      runMorph(applyDom);
    }
  }

  document.getElementById('post-home-link').addEventListener('click', function (e) {
    if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    exitPost('home', true, false);
  });

  document.getElementById('post-back-posts').addEventListener('click', function (e) {
    if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    exitPost('posts', true, false);
  });

  document.getElementById('post-go-contact').addEventListener('click', function (e) {
    if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    exitPost('contact', true, false);
  });

  document.addEventListener('click', function (e) {
    // Diff-aware copy button inside code frames (omits deleted `[!code --]` lines)
    var copyBtn = e.target.closest('[data-copy-code]');
    if (copyBtn) {
      var frame = copyBtn.closest('.code-frame');
      if (frame && navigator.clipboard) {
        var lines = frame.querySelectorAll('.code-line:not(.is-del)');
        var textToCopy;
        if (lines.length) {
          textToCopy = Array.prototype.map.call(lines, function (ln) {
            return ln.dataset.empty ? '' : ln.textContent;
          }).join('\n');
        } else {
          var codeEl = frame.querySelector('pre code');
          textToCopy = codeEl ? codeEl.textContent : '';
        }
        navigator.clipboard.writeText(textToCopy).then(function () {
          copyBtn.textContent = 'copied';
          copyBtn.classList.add('is-copied');
          setTimeout(function () {
            copyBtn.textContent = 'copy';
            copyBtn.classList.remove('is-copied');
          }, 1200);
        }).catch(function () {});
      }
      return;
    }

    var tocJump = e.target.closest('[data-toc-jump]');
    if (tocJump) {
      e.preventDefault();
      var hEl = document.getElementById(tocJump.dataset.tocJump);
      if (hEl) {
        hEl.scrollIntoView({ behavior: 'smooth', block: 'start' });
        focusTargetWithoutJump(hEl);
      }
      return;
    }

    var fnJump = e.target.closest('[data-fn-jump]');
    if (fnJump) {
      e.preventDefault();
      var fnEl = document.getElementById('fn-' + fnJump.dataset.fnJump);
      if (fnEl) {
        fnEl.scrollIntoView({ behavior: 'smooth', block: 'center' });
        focusTargetWithoutJump(fnEl);
      }
      return;
    }

    var fnBack = e.target.closest('[data-fn-back]');
    if (fnBack) {
      e.preventDefault();
      var refEl = document.getElementById('fnref-' + fnBack.dataset.fnBack);
      if (refEl) {
        refEl.scrollIntoView({ behavior: 'smooth', block: 'center' });
        var refAnchor = refEl.querySelector('a') || refEl;
        focusTargetWithoutJump(refAnchor);
      }
      return;
    }

    var noteLink = e.target.closest('[data-open-note]');
    if (noteLink && noteLink.id !== 'latest-note-link') {
      if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      e.preventDefault();
      openNote(noteLink.dataset.openNote, noteLink, true, false);
      return;
    }

    var jumpTag = e.target.closest('[data-jump-tag]');
    if (jumpTag) {
      var nextTag = jumpTag.dataset.jumpTag;
      var hasKnownBtn = Array.prototype.some.call(tagBtns, function (b) { return b.dataset.tag === nextTag; });
      activeTag = hasKnownBtn ? nextTag : null;
      renderList();
      exitPost('posts', true, false);
    }
  });

  // Escape exits an open post without ever ejecting visitors off-domain
  document.addEventListener('keydown', function (e) {
    if (e.key !== 'Escape') return;
    if (e.target && /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName)) return;
    if (!layout.classList.contains('in-post')) return;
    e.preventDefault();
    if (currentDepth > 0 && isHttp) {
      history.back();
    } else {
      exitPost('posts', true, false);
    }
  });

  function parseCurrentLocation() {
    var pathMatch = window.location.pathname.match(/\/posts\/([a-z0-9-]+)(?:\/|\/index\.html)?$/);
    if (pathMatch) {
      return { view: 'post', slug: pathMatch[1] };
    }
    var rawHash = (window.location.hash || '').replace(/^#/, '');
    if (rawHash === 'posts' || rawHash === 'view-posts') return { view: 'tab', tab: 'posts' };
    if (rawHash === 'contact' || rawHash === 'view-contact') return { view: 'tab', tab: 'contact' };
    if (rawHash === 'home' || rawHash === 'view-home') return { view: 'tab', tab: 'home' };
    if (rawHash && allNotes.some(function (n) { return n.slug === rawHash; })) {
      return { view: 'post', slug: rawHash };
    }
    if (rawHash) {
      return { view: 'anchor', id: rawHash };
    }
    return { view: 'tab', tab: 'home' };
  }

  window.addEventListener('popstate', function (e) {
    currentDepth = (e.state && typeof e.state.depth === 'number') ? e.state.depth : 0;
    var target = (e.state && e.state.view) ? e.state : parseCurrentLocation();

    // Pure in-page #anchor change on the current view: let native browser scroll work
    if (target.view === 'anchor') {
      return;
    }
    if (target.view === 'post') {
      if (layout.classList.contains('in-post') && currentSlug === target.slug) {
        return;
      }
      openNote(target.slug, null, false, false);
    } else {
      var tab = target.tab || 'home';
      if (layout.classList.contains('in-post')) {
        exitPost(tab, false, false);
      } else {
        setTab(tab, false);
      }
    }
  });

  function applyTheme(next, persist) {
    if (next !== 'dark' && next !== 'light') return;
    root.classList.add('theme-ready');
    root.dataset.theme = next;
    if (persist) {
      localStorage.setItem('fc-theme', next);
    }
  }

  document.querySelectorAll('[data-toggle-theme]').forEach(function (el) {
    el.addEventListener('click', function () {
      applyTheme(root.dataset.theme === 'dark' ? 'light' : 'dark', true);
    });
  });

  var colorQuery = window.matchMedia('(prefers-color-scheme: dark)');
  if (colorQuery && colorQuery.addEventListener) {
    colorQuery.addEventListener('change', function (e) {
      if (!localStorage.getItem('fc-theme')) {
        applyTheme(e.matches ? 'dark' : 'light', false);
      }
    });
  }

  function applyTabState(next) {
    activeTab = next;
    tabs.forEach(function (t) {
      var isAct = t.dataset.tab === next;
      t.classList.toggle('is-active', isAct);
      if (isAct) {
        t.setAttribute('aria-current', 'page');
      } else {
        t.removeAttribute('aria-current');
      }
    });
    views.forEach(function (v) {
      v.hidden = v.id !== 'view-' + next;
    });
    layout.classList.toggle('is-posts', next === 'posts');
  }

  function setTab(next, shouldPush) {
    if (next === activeTab) return;
    if (shouldPush) {
      var hashSuffix = next === 'home' ? '' : ('#view-' + next);
      var targetUrl = isHttp
        ? (siteRootUrl.href + hashSuffix)
        : (hashSuffix || window.location.pathname);
      pushUrl({ view: 'tab', tab: next }, targetUrl);
    }
    clearMorphTargets();
    runMorph(function () {
      applyTabState(next);
    });
  }

  tabs.forEach(function (t) {
    t.addEventListener('click', function (e) {
      if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      e.preventDefault();
      var target = t.dataset.tab;
      setTab(activeTab === target ? 'home' : target, true);
    });
  });

  homeReset.addEventListener('click', function (e) {
    if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    setTab('home', true);
  });

  // Same-origin guarded postMessage handler (for archived dev switcher compatibility)
  window.addEventListener('message', function (e) {
    if (window.location.protocol !== 'file:' && e.origin !== window.location.origin) return;
    if (!e.data || typeof e.data !== 'object') return;
    if (e.data.type === 'set-theme' && (e.data.theme === 'dark' || e.data.theme === 'light')) {
      applyTheme(e.data.theme, Boolean(e.data.persist));
    } else if (e.data.type === 'reset-theme') {
      localStorage.removeItem('fc-theme');
      applyTheme(window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light', false);
    }
  });

  renderList();

  // Stamp entry history state with depth: 0 so Escape knows the session boundary
  try {
    var initLoc = root.dataset.initialPost
      ? { view: 'post', slug: root.dataset.initialPost, depth: currentDepth }
      : Object.assign({}, parseCurrentLocation(), { depth: currentDepth });
    if (initLoc.view === 'anchor') initLoc = { view: 'tab', tab: 'home', depth: currentDepth };
    history.replaceState(initLoc, '');
  } catch (_) {}

  if (root.dataset.initialPost) {
    ensureMathRendered(articleEl);
    var fireInitialMount = function () {
      document.dispatchEvent(new CustomEvent('post:mount', { detail: { slug: root.dataset.initialPost, container: articleEl } }));
    };
    if (document.readyState === 'loading') {
      document.addEventListener('DOMContentLoaded', fireInitialMount, { once: true });
    } else {
      setTimeout(fireInitialMount, 0);
    }
  } else {
    var initial = parseCurrentLocation();
    if (initial.view === 'post') {
      openNote(initial.slug, null, false, true);
    } else if (initial.view === 'tab' && initial.tab !== 'home') {
      applyTabState(initial.tab);
    }
  }
})();
