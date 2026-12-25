/* FitNetics Selectable Logo System (4 Designs x Light/Dark Variants) */

window.FitNeticsLogos = (() => {
  const STYLES = ["sage", "paper", "cream", "oled"];

  function getLogoSvg(style = "sage", mode = "light") {
    const s = STYLES.includes(style) ? style : "sage";
    const dark = mode === "dark";

    if (s === "sage") {
      const bg = dark ? "#18261E" : "#EDF2EE";
      const ring = dark ? "#253B2E" : "#D4E0D7";
      const arc = dark ? "#52B788" : "#2D6A4F";
      const mainF = dark ? "#FFFFFF" : "#18261E";
      const spark = dark ? "#95D5B2" : "#2D6A4F";
      return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512" width="100%" height="100%">
        <rect width="512" height="512" rx="124" fill="${bg}"/>
        <circle cx="256" cy="256" r="190" fill="none" stroke="${ring}" stroke-width="5"/>
        <path d="M 134 378 A 172 172 0 1 1 392 152" fill="none" stroke="${arc}" stroke-width="15" stroke-linecap="round"/>
        <rect x="174" y="138" width="44" height="236" rx="22" fill="${mainF}"/>
        <path d="M 196 138 H 332 C 344 138 352 146 352 158 C 352 172 340 182 324 182 H 196 Z" fill="${mainF}"/>
        <path d="M 196 238 H 286 C 304 238 318 250 318 262 C 318 274 304 282 286 282 H 196 Z" fill="${arc}"/>
        <path d="M 358 316 L 366 340 L 390 348 L 366 356 L 358 380 L 350 356 L 326 348 L 350 340 Z" fill="${spark}"/>
      </svg>`;
    }

    if (s === "paper") {
      const bg = dark ? "#14161B" : "#F6F7F8";
      const border = dark ? "#2A2E38" : "#E2E5E9";
      const track = dark ? "#232730" : "#E6E9ED";
      const fg = dark ? "#F4F5F7" : "#13151A";
      const dot = dark ? "#34D399" : "#10B981";
      return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512" width="100%" height="100%">
        <rect width="512" height="512" rx="124" fill="${bg}"/>
        <rect x="10" y="10" width="492" height="492" rx="114" fill="none" stroke="${border}" stroke-width="4"/>
        <circle cx="256" cy="256" r="168" fill="none" stroke="${track}" stroke-width="20"/>
        <path d="M 256 88 A 168 168 0 1 1 102 324" fill="none" stroke="${fg}" stroke-width="20" stroke-linecap="round"/>
        <path d="M 192 154 H 334 L 314 196 H 236 V 242 H 304 L 286 282 H 236 V 360 H 192 Z" fill="${fg}"/>
        <circle cx="348" cy="175" r="20" fill="${dot}"/>
      </svg>`;
    }

    if (s === "cream") {
      const bg = dark ? "#211C17" : "#FAF7F2";
      const frame = dark ? "#3A3128" : "#E5DCCB";
      const fg = dark ? "#FAF7F2" : "#211C17";
      const gold = dark ? "#D4A373" : "#B48454";
      return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512" width="100%" height="100%">
        <rect width="512" height="512" rx="124" fill="${bg}"/>
        <rect x="24" y="24" width="464" height="464" rx="102" fill="none" stroke="${frame}" stroke-width="4"/>
        <circle cx="256" cy="256" r="174" fill="none" stroke="${fg}" stroke-width="6" stroke-dasharray="760 340" transform="rotate(-32 256 256)"/>
        <path d="M 184 150 H 332 V 190 C 319 170 304 166 280 166 H 236 V 244 H 284 C 300 244 308 236 312 224 H 320 V 282 H 312 C 308 270 300 262 284 262 H 236 V 344 C 236 354 242 360 256 362 H 184 V 354 C 198 352 202 348 202 336 V 174 C 202 162 198 158 184 156 Z" fill="${fg}"/>
        <path d="M 378 122 L 384 140 L 402 146 L 384 152 L 378 170 L 372 152 L 354 146 L 372 140 Z" fill="${gold}"/>
        <circle cx="144" cy="376" r="9" fill="${gold}"/>
      </svg>`;
    }

    // oled
    const bg = dark ? "#050608" : "#FFFFFF";
    const rim = dark ? "#1E232B" : "#DCE1E8";
    const frameFg = dark ? "#FFFFFF" : "#090B0E";
    const pulse = dark ? "#52B788" : "#059669";
    const tip = dark ? "#A7F3D0" : "#34D399";
    return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512" width="100%" height="100%">
      <rect width="512" height="512" rx="124" fill="${bg}"/>
      <rect x="8" y="8" width="496" height="496" rx="116" fill="none" stroke="${rim}" stroke-width="4"/>
      <path d="M 164 380 V 144 C 164 134 172 126 182 126 H 352" fill="none" stroke="${frameFg}" stroke-width="32" stroke-linecap="round" stroke-linejoin="round"/>
      <path d="M 218 380 V 184 H 344" fill="none" stroke="#64748B" stroke-width="10" stroke-linecap="round" stroke-linejoin="round" opacity="0.5"/>
      <polyline points="122,270 198,270 226,226 254,308 286,250 314,270 374,270" fill="none" stroke="${pulse}" stroke-width="26" stroke-linecap="round" stroke-linejoin="round"/>
      <circle cx="374" cy="270" r="14" fill="${tip}"/>
    </svg>`;
  }

  function applyBrandLogos(style = "sage", logoMode = "auto", resolvedTheme = "light") {
    const variant = logoMode === "light" || logoMode === "dark" ? logoMode : resolvedTheme === "dark" ? "dark" : "light";
    const svg = getLogoSvg(style, variant);

    document.querySelectorAll(".brand-mark").forEach((el) => {
      el.innerHTML = svg;
      el.classList.remove("logo-pop");
      void el.offsetWidth;
      el.classList.add("logo-pop");
    });

    document.querySelectorAll("[data-logo-thumb]").forEach((el) => {
      el.innerHTML = getLogoSvg(el.dataset.logoThumb || "sage", variant);
    });

    const iconLink = document.querySelector("link[rel='icon']");
    if (iconLink) {
      iconLink.setAttribute("href", `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`);
    }
    return variant;
  }

  return { STYLES, getLogoSvg, applyBrandLogos };
})();
