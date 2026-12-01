import React, { useEffect, useRef, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useLocale } from './locale';
import { ArrowLeft, Check, Eye, EyeOff, Globe2, LockKeyhole, ShieldCheck, SteeringWheel, UserRound } from 'lucide-react';
import { api } from './api';
import { brandLogo, cityPhoto } from './brand';

const copy = {
  en: ['Your city. Your journey.', 'Book a ride, send a package, or start earning behind the wheel.', 'Welcome to GoCity', 'Choose how you want to continue.', 'I’m a User', 'Book rides and deliveries', 'I’m a Driver', 'Drive, deliver and earn', 'Continue', 'Terms', 'Privacy policy'],
  hi: ['आपका शहर। आपका सफ़र।', 'राइड बुक करें, पार्सल भेजें या गाड़ी चलाकर कमाएँ।', 'GoCity में आपका स्वागत है', 'आगे बढ़ने का तरीका चुनें।', 'मैं यात्री हूँ', 'राइड और डिलीवरी बुक करें', 'मैं ड्राइवर हूँ', 'गाड़ी चलाएँ, डिलीवरी करें और कमाएँ', 'जारी रखें', 'शर्तें', 'गोपनीयता नीति'],
  gu: ['તમારું શહેર. તમારી સફર.', 'રાઇડ બુક કરો, પાર્સલ મોકલો અથવા વાહન ચલાવીને કમાઓ.', 'GoCity પર આપનું સ્વાગત છે', 'આગળ વધવા માટે વિકલ્પ પસંદ કરો.', 'હું મુસાફર છું', 'રાઇડ અને ડિલિવરી બુક કરો', 'હું ડ્રાઇવર છું', 'વાહન ચલાવો, ડિલિવરી કરો અને કમાઓ', 'આગળ વધો', 'શરતો', 'ગોપનીયતા નીતિ'],
};
export function Logo() { return <img className="brand-logo" src={brandLogo} alt="GoCity Cruiser" width={384} height={333} />; }
export function Language({ value, onChange }) {
  const t = useLocale();
  return <label className="language"><Globe2 size={17} /><select aria-label={t("Language")} value={value} onChange={event => onChange(event.target.value)}><option value="en">English</option><option value="hi">हिन्दी</option><option value="gu">ગુજરાતી</option></select></label>;
}

export function Welcome({ role, setRole, language, setLanguage, navigate }) {
  const t = useLocale();
  const [legal, setLegal] = useState('');
  const c = copy[language] || copy.en;
  return <main className="welcome">
    <header className="welcome-top"><Logo /><Language value={language} onChange={setLanguage} /></header>
    <div className="welcome-layout">
      <section className="city-story">
        <img className="city-image" src={cityPhoto} alt={t('A sedan and delivery rider on an Ahmedabad street')} fetchPriority="high" />
        <div className="city-shade" />
        <div className="city-copy"><h1>{c[0]}</h1><p>{c[1]}</p></div>
      </section>
      <section className="welcome-form">
        <div className="welcome-form-content">
          <h2>{c[2]}</h2><p>{c[3]}</p>
          <fieldset className="role-options"><legend className="sr-only">{t("Account type")}</legend>
            {[[UserRound, 'user', c[4], c[5]], [SteeringWheel, 'driver', c[6], c[7]]].map(([Icon, value, label, detail]) =>
              <label className={role === value ? 'role-option selected' : 'role-option'} key={value}>
                <input type="radio" name="role" checked={role === value} onChange={() => setRole(value)} />
                <span className="role-icon"><Icon size={23} /></span><span><strong>{label}</strong><small>{detail}</small></span>
                <span className="role-check">{role === value && <Check size={13} strokeWidth={3} />}</span>
              </label>)}
          </fieldset>
          <button className="btn primary wide" onClick={() => navigate('/login')}>{c[8]}</button>
          <div className="legal-links"><button onClick={() => setLegal('terms')}>{c[9]}</button><span>·</span><button onClick={() => setLegal('privacy')}>{c[10]}</button></div>
        </div>
      </section>
    </div>
    <footer className="welcome-bottom"><span>© {new Date().getFullYear()} CITY MOBILITY TECH LLP</span><a href="/admin/login" onClick={e => { e.preventDefault(); navigate('/admin/login'); }}>{t("Admin sign-in")}</a></footer>
    {legal && <dialog open className="legal-dialog"><h2>{legal === 'terms' ? c[9] : c[10]}</h2><p>{t(legal === 'terms' ? 'This development portal is for evaluating GoCity booking and driver workflows. Use demo account details and sample bookings.' : 'GoCity requests location access when you use a location feature. Use sample contact and document details in this development portal.')}</p><button className="btn primary" onClick={() => setLegal('')}>{t("Close")}</button></dialog>}
  </main>;
}

const initialDigits = () => Array(6).fill('');
export function useAuthOptions() {
  return useQuery({ queryKey: ['auth-options'], queryFn: () => api('/api/auth/options', { token: null }), retry: false });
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

const authContent = {
  login: ['Welcome back', 'Sign in to continue your journey.', 'Sign in'],
  register: ['Create your account', 'Start your journey with GoCity Cruiser.', 'Create account'],
  otp: ['Sign in with OTP', 'We’ll send a code to your mobile number.', 'Send code'],
  forgot: ['Reset your password', 'Enter the mobile number linked to your account.', 'Send reset code'],
};

export function AuthScreen({ role, mode, admin, changeMode, onComplete, onBack }) {
  const t = useLocale();
  const options = useAuthOptions();
  const [phone, setPhone] = useState('');
  const [email, setEmail] = useState('');
  const [preferSms, setPreferSms] = useState(false);
  const [name, setName] = useState('');
  const [password, setPassword] = useState('');
  const [shown, setShown] = useState(false);
  const [remember, setRemember] = useState(true);
  const [digits, setDigits] = useState(initialDigits);
  const [challenge, setChallenge] = useState(null);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);
  const inputs = useRef([]);
  const registration = mode === 'register';
  const codeMode = mode === 'otp' || mode === 'forgot';
  const emailRegistration = registration && options.data?.email_registration_required;
  const channel = challenge?.channel ?? (emailRegistration || (options.data?.email_otp && !preferSms) ? 'email' : 'sms');
  const available = channel === 'email' ? options.data?.email_otp : options.data?.sms_otp;
  const needsCode = codeMode || emailRegistration;
  const purpose = registration ? 'register' : mode === 'forgot' ? 'reset' : 'login';
  const seconds = useResendCountdown(challenge?.resendAt);

  useEffect(() => { setChallenge(null); setDigits(initialDigits()); setPassword(''); setError(''); setPreferSms(false); }, [mode]);
  useEffect(() => {
    if (challenge) inputs.current[0]?.focus();
  }, [challenge]);

  async function sendCode() {
    const byEmail = channel === 'email';
    const result = await api(byEmail ? '/api/auth/email/request' : '/api/auth/otp/request', {
      method: 'POST', body: { ...(byEmail ? { email } : { phone }), purpose }, token: null,
    });
    setChallenge({ channel, id: result.challenge_id, demo: result.simulated_otp,
      resendAt: Date.now() + (result.resend_after_seconds || 60) * 1000 });
    setDigits(initialDigits());
  }

  async function submit(event) {
    event.preventDefault();
    setError('');
    setBusy(true);
    try {
      let data;
      if (needsCode) {
        if (!challenge) return await sendCode();
        const otp = digits.join('');
        if (otp.length !== 6) throw new Error('Enter all six digits.');
        const byEmail = channel === 'email';
        const proof = byEmail ? { email, challenge_id: challenge.id, otp } : { phone, otp };
        if (mode === 'forgot') {
          await api(byEmail ? '/api/auth/email/reset' : '/api/auth/password/reset', {
            method: 'POST', body: { ...proof, new_password: password }, token: null,
          });
          setNotice('Password updated. Sign in with your new password.');
          changeMode('login');
          return;
        }
        const path = registration ? '/api/auth/email/register' : byEmail ? '/api/auth/email/login' : '/api/auth/otp/verify';
        const body = registration ? { ...proof, name, phone, password, role } : byEmail ? proof : { ...proof, purpose };
        data = await api(path, { method: 'POST', body, token: null });
      } else {
        const body = registration ? { name, phone, password, role } : { phone, password };
        data = await api(`/api/auth/${mode}`, { method: 'POST', body, token: null });
      }
      if (!data.access_token) throw new Error('No account found. Create your account to continue.');
      if (admin && data.user.role !== 'admin') throw new Error('An administrator account is required.');
      const user = await api('/api/auth/me', { token: data.access_token });
      onComplete(data.access_token, user, remember);
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  function updateDigits(index, value) {
    const clean = value.replace(/\D/g, '').slice(0, 6 - index);
    setDigits(previous => {
      const next = [...previous];
      if (!clean) next[index] = '';
      else [...clean].forEach((digit, offset) => { next[index + offset] = digit; });
      return next;
    });
    if (clean) inputs.current[Math.min(index + clean.length, 5)]?.focus();
  }

  const [heading, subtitle, action] = authContent[mode];
  const optionsNeeded = codeMode || registration;
  const canSubmit = !optionsNeeded || (options.isSuccess && (!needsCode || available || challenge));
  const description = channel === 'email' && codeMode
    ? (mode === 'forgot' ? 'Enter the email address linked to your account.' : 'We’ll send a code to your email address.') : subtitle;
  return <main className="auth-page">
    <div className="auth-left">
      <img src={cityPhoto} alt={t("Urban transport in Ahmedabad")} /><div className="city-shade" />
      <div className="auth-story"><h2>{t("Your city.")}<br />{t("Your journey.")}</h2></div>
    </div>
    <section className="auth-panel">
      <button className="back-link" onClick={onBack}><ArrowLeft size={18} /> {t("Back")}</button>
      <div className="auth-content">
        <Logo />
        {challenge && <div className="security-mark"><ShieldCheck size={26} /></div>}
        <h1>{t(challenge ? (channel === 'email' ? 'Verify your email' : 'Verify your number') : admin ? 'Administrator sign-in' : heading)}</h1>
        <p>{challenge ? (channel === 'email' ? t('Enter the 6-digit code sent to {email}.', { email }) : t('Enter the 6-digit code for +91 {phone}.', { phone })) : t(description)}</p>
        <form className="stack" onSubmit={submit}>
          {registration && !challenge && <label>{t("Full name")}<input required autoComplete="name" minLength={2} maxLength={100} value={name} onChange={e => setName(e.target.value)} /></label>}
          {!challenge && (!codeMode || channel === 'sms') && <label>{t("Mobile number")}<span className="input-group"><span>+91</span><input aria-label={t("Mobile number")} required type="tel" autoComplete="tel-national" pattern="[0-9]{10}" maxLength={10} value={phone} onChange={e => setPhone(e.target.value.replace(/\D/g, '').slice(0, 10))} placeholder="98765 43210" /></span></label>}
          {!challenge && needsCode && channel === 'email' && <label>{t('Email address')}<input required type="email" autoComplete="email" maxLength={254} value={email} onChange={e => setEmail(e.target.value)} /></label>}
          {challenge && <div className="otp-row" onPaste={e => { e.preventDefault(); updateDigits(0, e.clipboardData.getData('text')); }}>
            {digits.map((digit, index) => <input key={index} aria-label={t('Code digit {digit}', { digit: index + 1 })} ref={element => { inputs.current[index] = element; }} inputMode="numeric" autoComplete={index === 0 ? 'one-time-code' : 'off'} value={digit} onChange={e => updateDigits(index, e.target.value)} onKeyDown={e => { if (e.key === 'Backspace' && !digit && index) inputs.current[index - 1]?.focus(); }} />)}
          </div>}
          {(mode === 'login' || (registration && !challenge) || (mode === 'forgot' && challenge)) && <label>{mode === 'forgot' ? t("New password") : t("Password")}<span className="input-group"><input required type={shown ? 'text' : 'password'} autoComplete={mode === 'login' ? 'current-password' : 'new-password'} minLength={mode === 'login' ? undefined : 8} maxLength={128} value={password} onChange={e => setPassword(e.target.value)} placeholder={t("Enter password")} /><button className="icon-btn" type="button" aria-label={t(shown ? 'Hide password' : 'Show password')} onClick={() => setShown(!shown)}>{shown ? <EyeOff size={19} /> : <Eye size={19} />}</button></span></label>}
          {mode === 'login' && <div className="auth-options"><label className="checkbox"><input type="checkbox" checked={remember} onChange={e => setRemember(e.target.checked)} /> {t("Remember me")}</label>{!admin && <button className="text-btn" type="button" onClick={() => changeMode('forgot')}>{t("Forgot password?")}</button>}</div>}
          {challenge?.demo && <p className="notice" role="status">{t("Development OTP")} <strong>{challenge.demo}</strong></p>}
          {notice && mode === 'login' && <p className="notice" role="status">{t(notice)}</p>}
          {error && <p className="error" role="alert">{t(error)}</p>}
          {optionsNeeded && options.isError && <button className="text-btn" type="button" onClick={() => options.refetch()}>{t('Retry')}</button>}
          {!challenge && needsCode && options.isSuccess && !available && <p className="error" role="alert">{t('Verification is currently unavailable.')}</p>}
          <button className="btn primary wide" disabled={busy || !canSubmit}>{t(busy ? 'Please wait…' : challenge ? mode === 'forgot' ? 'Reset password' : 'Verify & continue' : emailRegistration ? 'Send code' : action)}</button>
        </form>
        {challenge ? <div className="auth-help"><button className="text-btn" disabled={seconds > 0 || busy} onClick={async () => { setError(''); setBusy(true); try { await sendCode(); } catch (err) { setError(err.message); } finally { setBusy(false); } }}>{seconds ? t('Resend code in {seconds}s', { seconds }) : t('Resend code')}</button><button className="text-btn" disabled={busy} onClick={() => { setChallenge(null); setError(''); }}>{t(channel === 'email' ? 'Change email address' : 'Change mobile number')}</button></div> : !admin && <div className="auth-help">
          {mode === 'login' && <>{(options.data?.email_otp || options.data?.sms_otp) && <button className="btn secondary wide" onClick={() => changeMode('otp')}><LockKeyhole size={17} /> {t("Login with OTP")}</button>}<p>{t("New to GoCity?")} <button className="text-btn" onClick={() => changeMode('register')}>{t("Create account")}</button></p></>}
          {codeMode && options.data?.email_otp && options.data?.sms_otp && <button className="text-btn" disabled={busy} onClick={() => { setPreferSms(!preferSms); setError(''); }}>{t(preferSms ? 'Use email instead' : 'Use SMS instead')}</button>}
          {mode !== 'login' && <p><button className="text-btn" onClick={() => changeMode('login')}>{t("Back to sign in")}</button></p>}
        </div>}
      </div>
    </section>
  </main>;
}
