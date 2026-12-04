import { useEffect, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useLocale } from './locale';
import { ArrowLeft, Globe2 } from 'lucide-react';
import { getAuthOptions } from './auth/mobile';
import { brandLogo, cityPhoto } from './brand';

export function Logo() { return <img className="brand-logo" src={brandLogo} alt="GoCity Cruiser" width={384} height={333} />; }
export function Language({ value, onChange }) {
  const t = useLocale();
  return <label className="language"><Globe2 size={17} /><select aria-label={t("Language")} value={value} onChange={event => onChange(event.target.value)}><option value="en">English</option><option value="hi">हिन्दी</option><option value="gu">ગુજરાતી</option></select></label>;
}

export function AuthLayout({ onBack, children }) {
  const t = useLocale();
  return <main className="auth-page">
    <div className="auth-left">
      <img src={cityPhoto} alt={t("Urban transport in Ahmedabad")} /><div className="city-shade" />
      <div className="auth-story"><h2>{t("Your city.")}<br />{t("Your journey.")}</h2></div>
    </div>
    <section className="auth-panel">
      <button className="back-link" onClick={onBack}><ArrowLeft size={18} /> {t("Back")}</button>
      <div className="auth-content">
        <Logo />
        {children}
      </div>
    </section>
  </main>;
}

export function useAuthOptions({ enabled = true } = {}) {
  return useQuery({
    queryKey: ['auth-options'],
    queryFn: getAuthOptions,
    retry: (failureCount, error) => failureCount < 2 && (error instanceof TypeError || error?.status >= 500),
    enabled,
  });
}

export function useResendCountdown(resendAt) {
  const [seconds, setSeconds] = useState(0);
  useEffect(() => {
    const tick = () => setSeconds(Math.max(0, Math.ceil(((resendAt || 0) - Date.now()) / 1000)));
    tick();
    if (!resendAt) return;
    const timer = setInterval(tick, 250);
    return () => clearInterval(timer);
  }, [resendAt]);
  return seconds;
}
