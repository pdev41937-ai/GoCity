import { createContext, useContext, useMemo } from 'react';
import { translations } from './translations';

/** @typedef {(message: string, values?: Record<string, string | number>) => string} Translate */
/** @type {import('react').Context<Translate>} */
const Locale = createContext(message => message);

export function LocaleProvider({ language, children }) {
  const translate = useMemo(() => (message, values) => {
    if (typeof message !== 'string') return message;
    const pattern = translations.get(message)?.[language] || message;
    return values ? pattern.replace(/\{(\w+)\}/g, (whole, key) => values[key] ?? whole) : pattern;
  }, [language]);
  return <Locale.Provider value={translate}>{children}</Locale.Provider>;
}

export function useLocale() {
  return useContext(Locale);
}
