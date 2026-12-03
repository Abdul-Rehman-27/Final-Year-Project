/** Theme taken from the HCI Assignment 2 prototype: white + teal-green. */
export default {
  content: ["./index.html", "./src/**/*.{js,jsx}"],
  theme: {
    extend: {
      colors: {
        brand: {
          deep: "#0B5F58",
          50: "#F0FDFA",
          100: "#CCFBF1",
          tint: "#DDEFEA", // soft mint used for active menu item and badges
          200: "#99F6E4",
          600: "#0D9488",
          700: "#0F766E", // main teal
          800: "#115E59",
        },
        surface: "#F4F8F7",
        ink: { DEFAULT: "#0F2A27", muted: "#55706C", soft: "#4A6560" },
        line: "#D7E3E0",
        divider: "#E5EEEC",
        field: "#C3D3CF",
      },
      fontFamily: {
        sans: ["Lato", "system-ui", "sans-serif"],
        urdu: ["'Noto Nastaliq Urdu'", "serif"],
        portal: ["'DM Sans'", "system-ui", "sans-serif"],
      },
      boxShadow: {
        soft: "0 1px 2px rgba(15, 42, 39, 0.04), 0 4px 16px -6px rgba(15, 42, 39, 0.08)",
        lift: "0 2px 4px rgba(15, 42, 39, 0.05), 0 18px 36px -14px rgba(15, 118, 110, 0.28)",
        glow: "0 8px 22px -8px rgba(15, 118, 110, 0.6)",
        modal: "0 24px 64px -16px rgba(11, 95, 88, 0.35)",
      },
      backgroundImage: {
        "brand-gradient": "linear-gradient(135deg, #0D9488 0%, #0F766E 55%, #0B5F58 100%)",
        "brand-soft": "linear-gradient(135deg, #F0FDFA 0%, #DDEFEA 100%)",
      },
      keyframes: {
        "fade-in": { from: { opacity: "0" }, to: { opacity: "1" } },
        "fade-up": {
          from: { opacity: "0", transform: "translateY(12px)" },
          to: { opacity: "1", transform: "translateY(0)" },
        },
        "scale-in": {
          from: { opacity: "0", transform: "scale(.96) translateY(8px)" },
          to: { opacity: "1", transform: "scale(1) translateY(0)" },
        },
        "drawer-ltr": { from: { transform: "translateX(-100%)" }, to: { transform: "translateX(0)" } },
        "drawer-rtl": { from: { transform: "translateX(100%)" }, to: { transform: "translateX(0)" } },
        shimmer: { "100%": { transform: "translateX(100%)" } },
        float: {
          "0%, 100%": { transform: "translate(0, 0) scale(1)" },
          "50%": { transform: "translate(18px, -22px) scale(1.06)" },
        },
        scanline: {
          "0%, 100%": { top: "18%" },
          "50%": { top: "80%" },
        },
        bell: {
          "0%, 80%, 100%": { transform: "rotate(0)" },
          "84%": { transform: "rotate(14deg)" },
          "88%": { transform: "rotate(-12deg)" },
          "92%": { transform: "rotate(8deg)" },
          "96%": { transform: "rotate(-4deg)" },
        },
        "pulse-ring": {
          "0%": { boxShadow: "0 0 0 0 rgba(13, 148, 136, 0.45)" },
          "100%": { boxShadow: "0 0 0 10px rgba(13, 148, 136, 0)" },
        },
      },
      animation: {
        "fade-in": "fade-in .25s ease-out both",
        "fade-up": "fade-up .45s cubic-bezier(.22,1,.36,1) both",
        "scale-in": "scale-in .28s cubic-bezier(.22,1,.36,1) both",
        "drawer-ltr": "drawer-ltr .3s cubic-bezier(.22,1,.36,1) both",
        "drawer-rtl": "drawer-rtl .3s cubic-bezier(.22,1,.36,1) both",
        shimmer: "shimmer 1.4s infinite",
        float: "float 14s ease-in-out infinite",
        "float-slow": "float 20s ease-in-out infinite reverse",
        "pulse-ring": "pulse-ring 1.8s ease-out infinite",
        bell: "bell 2.4s ease-in-out infinite",
        scanline: "scanline 2.6s ease-in-out infinite",
      },
    },
  },
  plugins: [],
};
