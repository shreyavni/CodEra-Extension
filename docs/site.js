(() => {
  "use strict";

  document.documentElement.classList.add("js");

  /* ---------------------------------------------------------------- */
  /* Header + mobile navigation                                        */
  /* ---------------------------------------------------------------- */

  const header = document.querySelector(".site-header");
  const nav = document.getElementById("siteNav");
  const menuToggle = document.getElementById("menuToggle");

  function closeMenu() {
    if (!nav || !menuToggle) return;
    nav.classList.remove("is-open");
    menuToggle.setAttribute("aria-expanded", "false");
    menuToggle.setAttribute("aria-label", "Open menu");
  }

  function updateHeader() {
    if (header) header.classList.toggle("is-scrolled", window.scrollY > 12);
  }
  updateHeader();
  window.addEventListener("scroll", updateHeader, { passive: true });

  if (menuToggle && nav) {
    menuToggle.addEventListener("click", () => {
      const isOpen = nav.classList.toggle("is-open");
      menuToggle.setAttribute("aria-expanded", String(isOpen));
      menuToggle.setAttribute("aria-label", isOpen ? "Close menu" : "Open menu");
    });
    nav.querySelectorAll("a").forEach((link) => link.addEventListener("click", closeMenu));
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape") closeMenu();
    });
    document.addEventListener("click", (event) => {
      if (!nav.classList.contains("is-open")) return;
      if (nav.contains(event.target) || menuToggle.contains(event.target)) return;
      closeMenu();
    });
  }

  /* ---------------------------------------------------------------- */
  /* Scroll reveal                                                     */
  /* ---------------------------------------------------------------- */

  const revealItems = Array.from(document.querySelectorAll(".reveal"));
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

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
      if (reduceMotion) return;
      window.clearInterval(autoTimer);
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
      });
      heroStage.addEventListener("mouseleave", () => {
        hoverPaused = false;
        resetAuto();
      });
      heroStage.addEventListener("focusin", () => {
        focusPaused = true;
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
    });

    renderStack();
    resetAuto();
  }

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

  const copyButton = document.getElementById("copySetup");
  if (copyButton) {
    copyButton.addEventListener("click", async () => {
      const target = document.getElementById(copyButton.dataset.copyTarget || "");
      if (!target) return;
      const copied = await copyText(target.textContent || "");
      const label = copyButton.querySelector("span");
      if (label) label.textContent = copied ? "Copied!" : "Select & copy";
      copyButton.classList.toggle("is-copied", copied);
      window.setTimeout(() => {
        if (label) label.textContent = "Copy";
        copyButton.classList.remove("is-copied");
      }, 1800);
    });
  }

  /* ---------------------------------------------------------------- */
  /* Screenshot tabs + lightbox                                        */
  /* ---------------------------------------------------------------- */

  const galleryTabs = Array.from(document.querySelectorAll(".showcase-tab"));
  const showcaseImage = document.getElementById("showcaseImage");
  const showcaseTitle = document.getElementById("showcaseTitle");
  const showcaseDesc = document.getElementById("showcaseDesc");
  const showcaseOpen = document.getElementById("showcaseOpen");

  function selectTab(tab) {
    if (!showcaseImage) return;
    galleryTabs.forEach((item) => {
      const active = item === tab;
      item.classList.toggle("is-active", active);
      item.setAttribute("aria-selected", String(active));
    });
    showcaseImage.src = tab.dataset.image || "";
    showcaseImage.alt = tab.dataset.alt || "";
    if (showcaseTitle) showcaseTitle.textContent = tab.dataset.title || "";
    if (showcaseDesc) showcaseDesc.textContent = tab.dataset.desc || "";
  }

  galleryTabs.forEach((tab) => {
    tab.addEventListener("click", () => selectTab(tab));
    tab.addEventListener("keydown", (event) => {
      if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
      event.preventDefault();
      const index = galleryTabs.indexOf(tab);
      const step = event.key === "ArrowRight" ? 1 : -1;
      const next = galleryTabs[(index + step + galleryTabs.length) % galleryTabs.length];
      selectTab(next);
      next.focus();
    });
  });

  const lightbox = document.getElementById("lightbox");
  const lightboxImage = document.getElementById("lightboxImage");
  const lightboxClose = document.getElementById("lightboxClose");

  function closeLightbox() {
    if (!lightbox) return;
    lightbox.hidden = true;
    document.body.style.overflow = "";
  }

  if (showcaseOpen && lightbox && lightboxImage) {
    showcaseOpen.addEventListener("click", () => {
      if (!showcaseImage) return;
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
