import { createContext, useContext, useEffect, useMemo } from "react";
import { translate } from "../i18n/index.js";

const LanguageContext = createContext(null);

// The portal screens are English only. (The medical assistant chatbot handles
// English, Roman Urdu and Urdu on its own - it does not depend on this setting.)
const LANG = "en";
const noop = () => {};
const t = (key) => translate(LANG, key);

export function LanguageProvider({ children }) {
  useEffect(() => {
    document.documentElement.lang = LANG;
    document.documentElement.dir = "ltr";
    try {
      localStorage.removeItem("ch_lang"); // old saved choice from the EN/Urdu switch
    } catch {
      /* storage unavailable - ignore */
    }
  }, []);

  const value = useMemo(() => ({ lang: LANG, setLang: noop, t, isRtl: false }), []);
  return <LanguageContext.Provider value={value}>{children}</LanguageContext.Provider>;
}

export function useLanguage() {
  const ctx = useContext(LanguageContext);
  if (!ctx) throw new Error("useLanguage must be used inside <LanguageProvider>");
  return ctx;
}
