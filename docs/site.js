(() => {
  "use strict";

  document.documentElement.classList.add("js");

  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  /* ---------------------------------------------------------------- */
  /* Header, mobile navigation, active section & scroll chrome         */
  /* ---------------------------------------------------------------- */

  const header = document.querySelector(".site-header");
  const nav = document.getElementById("siteNav");
  const menuToggle = document.getElementById("menuToggle");
  const navPill = document.getElementById("navPill");
  const scrollProgress = document.getElementById("scrollProgress");
  const backToTop = document.getElementById("backToTop");

  function closeMenu() {
    if (!nav || !menuToggle) return;
    nav.classList.remove("is-open");
    menuToggle.setAttribute("aria-expanded", "false");
    menuToggle.setAttribute("aria-label", "Open menu");
  }

  function updateHeader() {
    if (header) header.classList.toggle("is-scrolled", window.scrollY > 10);
  }

  if (menuToggle && nav) {
    menuToggle.addEventListener("click", () => {
      const isOpen = nav.classList.toggle("is-open");
      menuToggle.setAttribute("aria-expanded", String(isOpen));
      menuToggle.setAttribute("aria-label", isOpen ? "Close menu" : "Open menu");
    });
    nav.querySelectorAll("a").forEach((link) => link.addEventListener("click", closeMenu));
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && nav.classList.contains("is-open")) {
        closeMenu();
        menuToggle.focus();
      }
    });
    document.addEventListener("click", (event) => {
      if (!nav.classList.contains("is-open")) return;
      if (nav.contains(event.target) || menuToggle.contains(event.target)) return;
      closeMenu();
    });
  }

  const navLinks = nav ? Array.from(nav.querySelectorAll('a[href^="#"]')) : [];
  let currentNavLink = null;

  function moveNavPill(link) {
    if (!navPill || !nav || !link) {
      if (navPill) navPill.classList.remove("is-ready");
      return;
    }
    const linkRect = link.getBoundingClientRect();
    const navRect = nav.getBoundingClientRect();
    const wasReady = navPill.classList.contains("is-ready");
    navPill.style.width = `${linkRect.width}px`;
    navPill.style.setProperty("--pill-x", `${linkRect.left - navRect.left}px`);
    if (wasReady) return;
    window.requestAnimationFrame(() => navPill.classList.add("is-ready"));
  }

  function updateActiveNav() {
    if (!navLinks.length) return;
    const offset = 140;
    let active = null;
    for (const link of navLinks) {
      const id = link.getAttribute("href").slice(1);
      const target = document.getElementById(id);
      if (!target) continue;
      const rect = target.getBoundingClientRect();
      if (rect.top <= offset && rect.bottom > offset) {
        active = link;
        break;
      }
    }
    if (active === currentNavLink) {
      if (active) moveNavPill(active);
      return;
    }
    currentNavLink = active;
    navLinks.forEach((link) => link.classList.toggle("is-current", link === active));
    if (active) moveNavPill(active);
    else if (navPill) navPill.classList.remove("is-ready");
  }

  let scrollTicking = false;

  function updateScrollUi() {
    scrollTicking = false;
    const y = window.scrollY || window.pageYOffset || 0;
    if (header) header.classList.toggle("is-scrolled", y > 10);

    if (scrollProgress) {
      const max = document.documentElement.scrollHeight - window.innerHeight;
      const ratio = max > 0 ? Math.min(1, Math.max(0, y / max)) : 0;
      scrollProgress.style.transform = `scaleX(${ratio})`;
    }

    if (backToTop) backToTop.classList.toggle("is-visible", y > 640);
    updateActiveNav();
  }

  function requestScrollUi() {
    if (scrollTicking) return;
    scrollTicking = true;
    window.requestAnimationFrame(updateScrollUi);
  }

  updateHeader();
  updateScrollUi();
  window.addEventListener("scroll", requestScrollUi, { passive: true });
  window.addEventListener("resize", () => {
    if (window.innerWidth > 940) closeMenu();
    requestScrollUi();
  });

  if (document.fonts && document.fonts.ready) {
    document.fonts.ready.then(requestScrollUi);
  }

  if (backToTop) {
    backToTop.addEventListener("click", () => {
      window.scrollTo({ top: 0, behavior: reduceMotion ? "auto" : "smooth" });
    });
  }

  /* ---------------------------------------------------------------- */
  /* Scroll reveal                                                     */
  /* ---------------------------------------------------------------- */

  const revealItems = Array.from(document.querySelectorAll(".reveal"));

  document.querySelectorAll(".bento-grid").forEach((grid) => {
    Array.from(grid.querySelectorAll(".reveal")).forEach((item, index) => {
      item.style.setProperty("--reveal-delay", `${Math.min(index, 5) * 70}ms`);
    });
  });

  if (reduceMotion || !("IntersectionObserver" in window)) {
    revealItems.forEach((item) => item.classList.add("is-visible"));
  } else {
    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (!entry.isIntersecting) continue;
          entry.target.classList.add("is-visible");
          observer.unobserve(entry.target);
        }
      },
      { threshold: 0.12, rootMargin: "0px 0px -40px 0px" }
    );
    revealItems.forEach((item) => observer.observe(item));
  }

  /* ---------------------------------------------------------------- */
  /* Swappable hero feature cards                                      */
  /* ---------------------------------------------------------------- */

  const featureStack = document.getElementById("featureStack");
  const slides = featureStack ? Array.from(featureStack.querySelectorAll(".feature-slide")) : [];
  const featureWords = Array.from(document.querySelectorAll(".feature-word"));
  const featureIndex = document.querySelector(".feature-index");
  const stackPrev = document.getElementById("stackPrev");
  const stackNext = document.getElementById("stackNext");
  const stackCount = document.getElementById("stackCount");
  const heroStage = document.querySelector(".hero-stage");
  const stackMeter = document.getElementById("stackMeter");
  const stackMeterWrap = stackMeter ? stackMeter.closest(".stack-meter") : null;

  if (featureStack && slides.length) {
    const accents = {
      violet: "#cbb9ff",
      pink: "#ffa5d1",
      lime: "#c9f36b",
      sky: "#9ed8ff",
      yellow: "#ffd21f",
    };
    let activeSlide = 0;
    let autoTimer = null;
    let hoverPaused = false;
    let focusPaused = false;
    let pointerStartX = null;
    let pointerStartY = null;
    let swiped = false;
    const total = slides.length;

    function syncPause() {
      const paused = hoverPaused || focusPaused || document.hidden;
      if (stackMeterWrap) stackMeterWrap.classList.toggle("is-paused", paused);
    }

    function restartMeter() {
      if (!stackMeter || reduceMotion) return;
      stackMeter.classList.remove("is-running");
      void stackMeter.offsetWidth;
      stackMeter.classList.add("is-running");
      syncPause();
    }

    function renderStack() {
      slides.forEach((slide, index) => {
        let offset = (index - activeSlide + total) % total;
        if (offset > total / 2) offset -= total;
        slide.dataset.pos = String(offset);
        slide.tabIndex = offset === 0 ? 0 : -1;
        slide.setAttribute("aria-pressed", String(offset === 0));
      });

      featureWords.forEach((word, index) => {
        const active = index === activeSlide;
        word.classList.toggle("is-active", active);
        word.setAttribute("aria-pressed", String(active));
      });

      if (featureIndex) {
        const tone = slides[activeSlide].dataset.tone || "violet";
        featureIndex.style.setProperty("--active-accent", accents[tone] || accents.violet);
      }

      if (stackCount) {
        stackCount.textContent = `${String(activeSlide + 1).padStart(2, "0")} / ${String(total).padStart(2, "0")}`;
      }
    }

    function resetAuto() {
      window.clearInterval(autoTimer);
      if (reduceMotion) return;
      restartMeter();
      autoTimer = window.setInterval(() => {
        if (hoverPaused || focusPaused || document.hidden) return;
        activeSlide = (activeSlide + 1) % total;
        renderStack();
      }, 5600);
    }

    function goTo(index) {
      activeSlide = ((index % total) + total) % total;
      renderStack();
      resetAuto();
    }

    function step(direction) {
      goTo(activeSlide + direction);
    }

    slides.forEach((slide, index) => {
      slide.addEventListener("click", () => {
        if (swiped) return;
        if (index === activeSlide) step(1);
        else goTo(index);
      });

      slide.addEventListener("keydown", (event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          if (index === activeSlide) step(1);
          else goTo(index);
        } else if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
          event.preventDefault();
          step(event.key === "ArrowRight" ? 1 : -1);
          slides[activeSlide].focus();
        }
      });
    });

    featureWords.forEach((word, index) => {
      word.addEventListener("click", () => goTo(index));
    });

    stackPrev?.addEventListener("click", () => step(-1));
    stackNext?.addEventListener("click", () => step(1));

    featureStack.addEventListener("pointerdown", (event) => {
      if (event.pointerType === "mouse" && event.button !== 0) return;
      pointerStartX = event.clientX;
      pointerStartY = event.clientY;
      swiped = false;
    });

    featureStack.addEventListener("pointerup", (event) => {
      if (pointerStartX === null) return;
      const dx = event.clientX - pointerStartX;
      const dy = event.clientY - pointerStartY;
      pointerStartX = null;
      pointerStartY = null;
      if (Math.abs(dx) > 42 && Math.abs(dx) > Math.abs(dy)) {
        swiped = true;
        step(dx < 0 ? 1 : -1);
        window.setTimeout(() => {
          swiped = false;
        }, 60);
      }
    });

    featureStack.addEventListener("pointercancel", () => {
      pointerStartX = null;
      pointerStartY = null;
    });

    if (heroStage) {
      heroStage.addEventListener("mouseenter", () => {
        hoverPaused = true;
        syncPause();
      });
      heroStage.addEventListener("mouseleave", () => {
        hoverPaused = false;
        resetAuto();
      });
      heroStage.addEventListener("focusin", () => {
        focusPaused = true;
        syncPause();
      });
      heroStage.addEventListener("focusout", (event) => {
        if (!heroStage.contains(event.relatedTarget)) {
          focusPaused = false;
          resetAuto();
        }
      });
    }

    document.addEventListener("visibilitychange", () => {
      if (!document.hidden) resetAuto();
      else syncPause();
    });

    renderStack();
    resetAuto();
  }

  /* ---------------------------------------------------------------- */
  /* Feature card pointer spotlight                                    */
  /* ---------------------------------------------------------------- */

  document.querySelectorAll(".feature-card").forEach((card) => {
    card.addEventListener("pointermove", (event) => {
      if (event.pointerType === "touch") return;
      const rect = card.getBoundingClientRect();
      card.style.setProperty("--mx", `${event.clientX - rect.left}px`);
      card.style.setProperty("--my", `${event.clientY - rect.top}px`);
    });
  });

  /* ---------------------------------------------------------------- */
  /* Copy setup command                                                */
  /* ---------------------------------------------------------------- */

  async function copyText(text) {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch {
      const textarea = document.createElement("textarea");
      textarea.value = text;
      textarea.setAttribute("readonly", "");
      textarea.style.position = "fixed";
      textarea.style.opacity = "0";
      document.body.appendChild(textarea);
      textarea.select();
      let copied = false;
      try {
        copied = document.execCommand("copy");
      } catch {
        copied = false;
      }
      textarea.remove();
      return copied;
    }
  }

  document.querySelectorAll(".copy-btn[data-copy-target]").forEach((copyButton) => {
    const label = copyButton.querySelector("span") || copyButton;
    const defaultLabel = label.textContent || "Copy";
    copyButton.addEventListener("click", async () => {
      const target = document.getElementById(copyButton.dataset.copyTarget || "");
      if (!target) return;
      const copied = await copyText(target.textContent || "");
      label.textContent = copied ? "Copied!" : "Select & copy";
      copyButton.classList.toggle("is-copied", copied);
      window.setTimeout(() => {
        label.textContent = defaultLabel;
        copyButton.classList.remove("is-copied");
      }, 1800);
    });
  });

  /* ---------------------------------------------------------------- */
  /* Screenshot tabs + lightbox                                        */
  /* ---------------------------------------------------------------- */

  const galleryTabs = Array.from(document.querySelectorAll(".showcase-tab"));
  const showcaseImage = document.getElementById("showcaseImage");
  const showcaseTitle = document.getElementById("showcaseTitle");
  const showcaseDesc = document.getElementById("showcaseDesc");
  const showcaseOpen = document.getElementById("showcaseOpen");

  galleryTabs.forEach((tab) => {
    if (!tab.dataset.image) return;
    const preload = new Image();
    preload.src = tab.dataset.image;
  });

  function selectTab(tab) {
    if (!showcaseImage) return;
    galleryTabs.forEach((item) => {
      const active = item === tab;
      item.classList.toggle("is-active", active);
      item.setAttribute("aria-selected", String(active));
    });

    const nextSrc = tab.dataset.image || "";
    if (showcaseImage.getAttribute("src") !== nextSrc) {
      showcaseImage.classList.add("is-swapping");
      showcaseImage.src = nextSrc;
      const finish = () => showcaseImage.classList.remove("is-swapping");
      if (typeof showcaseImage.decode === "function") {
        showcaseImage.decode().then(finish).catch(finish);
      } else {
        showcaseImage.addEventListener("load", finish, { once: true });
      }
    }

    showcaseImage.alt = tab.dataset.alt || "";
    if (showcaseTitle) showcaseTitle.textContent = tab.dataset.title || "";
    if (showcaseDesc) showcaseDesc.textContent = tab.dataset.desc || "";
  }

  galleryTabs.forEach((tab) => {
    tab.addEventListener("click", () => selectTab(tab));
    tab.addEventListener("keydown", (event) => {
      if (event.key !== "ArrowLeft" && event.key !== "ArrowRight" && event.key !== "Home" && event.key !== "End") {
        return;
      }
      event.preventDefault();
      const index = galleryTabs.indexOf(tab);
      let next;
      if (event.key === "Home") next = galleryTabs[0];
      else if (event.key === "End") next = galleryTabs[galleryTabs.length - 1];
      else {
        const direction = event.key === "ArrowRight" ? 1 : -1;
        next = galleryTabs[(index + direction + galleryTabs.length) % galleryTabs.length];
      }
      selectTab(next);
      next.focus();
    });
  });

  const lightbox = document.getElementById("lightbox");
  const lightboxImage = document.getElementById("lightboxImage");
  const lightboxClose = document.getElementById("lightboxClose");
  let lastFocused = null;

  function closeLightbox() {
    if (!lightbox) return;
    lightbox.hidden = true;
    document.body.style.overflow = "";
    if (lastFocused && typeof lastFocused.focus === "function") lastFocused.focus();
    lastFocused = null;
  }

  if (showcaseOpen && lightbox && lightboxImage) {
    showcaseOpen.addEventListener("click", () => {
      if (!showcaseImage) return;
      lastFocused = document.activeElement;
      lightboxImage.src = showcaseImage.src;
      lightboxImage.alt = showcaseImage.alt;
      lightbox.hidden = false;
      document.body.style.overflow = "hidden";
      lightboxClose?.focus();
    });
  }

  if (lightbox && lightboxClose) {
    lightboxClose.addEventListener("click", closeLightbox);
    lightbox.addEventListener("click", (event) => {
      if (event.target === lightbox) closeLightbox();
    });
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && !lightbox.hidden) closeLightbox();
    });
  }
})();
