import { useEffect, useRef, useState } from 'react';
import { Eye, EyeOff, LockKeyhole, ShieldCheck } from 'lucide-react';
import { Link } from 'react-router-dom';
import { api } from '../api';
import { AuthLayout, useResendCountdown } from '../Auth';
import { ErrorText } from '../Booking';
import { useLocale } from '../locale';

const initialDigits = () => Array(6).fill('');
const authContent = {
  login: ['Welcome back', 'Sign in to continue your journey.', 'Sign in'],
  register: ['Create your account', 'Start your journey with GoCity Cruiser.', 'Create account'],
  otp: ['Sign in with OTP', 'We’ll send a code to your mobile number.', 'Send code'],
  forgot: ['Reset your password', 'Enter the mobile number linked to your account.', 'Send reset code'],
};

export function LegacyAuth({ role, mode, admin, changeMode, onComplete, onBack, openMobile, options }) {
  const t = useLocale();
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
  const canSubmit = !needsCode || available || challenge;
  const description = channel === 'email' && codeMode
    ? (mode === 'forgot' ? 'Enter the email address linked to your account.' : 'We’ll send a code to your email address.') : subtitle;
  return <AuthLayout onBack={onBack}>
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
          {!challenge && needsCode && !available && <p className="error" role="alert">{t('Verification is currently unavailable.')}</p>}
          <button className="btn primary wide" disabled={busy || !canSubmit}>{t(busy ? 'Please wait…' : challenge ? mode === 'forgot' ? 'Reset password' : 'Verify & continue' : emailRegistration ? 'Send code' : action)}</button>
        </form>
        {challenge ? <div className="auth-help"><button className="text-btn" disabled={seconds > 0 || busy} onClick={async () => { setError(''); setBusy(true); try { await sendCode(); } catch (err) { setError(err.message); } finally { setBusy(false); } }}>{seconds ? t('Resend code in {seconds}s', { seconds }) : t('Resend code')}</button><button className="text-btn" disabled={busy} onClick={() => { setChallenge(null); setError(''); }}>{t(channel === 'email' ? 'Change email address' : 'Change mobile number')}</button></div> : !admin && <div className="auth-help">
          {mode === 'login' && <>{(options.data?.email_otp || options.data?.sms_otp) && <button className="btn secondary wide" onClick={() => changeMode('otp')}><LockKeyhole size={17} /> {t("Login with OTP")}</button>}<p>{t("New to GoCity?")} <button className="text-btn" onClick={() => changeMode('register')}>{t("Create account")}</button></p></>}
          {codeMode && options.data?.email_otp && options.data?.sms_otp && <button className="text-btn" disabled={busy} onClick={() => { setPreferSms(!preferSms); setError(''); }}>{t(preferSms ? 'Use email instead' : 'Use SMS instead')}</button>}
          {mode === 'login' && openMobile && <button className="text-btn" onClick={openMobile}>{t('Continue with SMS OTP')}</button>}
          {mode !== 'login' && <p><button className="text-btn" onClick={() => changeMode('login')}>{t("Back to sign in")}</button></p>}
        </div>}
  </AuthLayout>;
}

export function EmailEnrollment({ profile, refreshProfile, options }) {
  const t = useLocale();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [otp, setOtp] = useState('');
  const [challenge, setChallenge] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const seconds = useResendCountdown(challenge?.resendAt);

  async function enroll(verify) {
    setError('');
    setBusy(true);
    try {
      const body = { email, current_password: password };
      if (verify) {
        await api('/api/auth/email/enroll/verify', { method: 'POST', body: { ...body, challenge_id: challenge.id, otp } });
        setPassword('');
        setChallenge(null);
        await refreshProfile();
      } else {
        const result = await api('/api/auth/email/enroll/request', { method: 'POST', body });
        setChallenge({ id: result.challenge_id, resendAt: Date.now() + result.resend_after_seconds * 1000 });
        setOtp('');
      }
    } catch (cause) { setError(cause.message); }
    finally { setBusy(false); }
  }

  if (profile.email) return <p>{t('Verified email')}{' '}{profile.email}</p>;
  if (!options.data?.email_otp) return null;
  return <details><summary>{t('Add a recovery email')}</summary>
    <form className="stack phone-change" onSubmit={event => { event.preventDefault(); enroll(Boolean(challenge)); }}>
      <label>{t('Email address')}<input required type="email" autoComplete="email" maxLength={254} readOnly={!!challenge} value={email} onChange={e => setEmail(e.target.value)} /></label>
      <label>{t('Current password')}<input required type="password" autoComplete="current-password" maxLength={128} value={password} onChange={e => setPassword(e.target.value)} /></label>
      {challenge && <label>{t('Verification code')}<input required inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6} value={otp} onChange={e => setOtp(e.target.value.replace(/\D/g, '').slice(0, 6))} /></label>}
      {error && <p className="error" role="alert">{t(error)}</p>}
      <button className="btn secondary" disabled={busy}>{t(challenge ? 'Verify your email' : 'Send code')}</button>
      {challenge && <div className="actions">
        <button className="text-btn" type="button" disabled={busy || !password || seconds > 0} onClick={() => enroll(false)}>{seconds ? t('Resend code in {seconds}s', { seconds }) : t('Resend code')}</button>
        <button className="text-btn" type="button" disabled={busy} onClick={() => { setChallenge(null); setError(''); }}>{t('Change email address')}</button>
      </div>}
    </form>
  </details>;
}

export function ChangePassword({ backUrl, signOut }) {
  const t = useLocale();
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);

  async function submit(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const fields = new FormData(form);
    const next = fields.get('next');
    if (next !== fields.get('confirm')) {
      setError('The new passwords do not match.');
      return;
    }
    setError('');
    setSaving(true);
    try {
      await api('/api/auth/password/change', {
        method: 'POST',
        body: { current_password: fields.get('current'), new_password: next },
      });
      form.reset();
      signOut(true);
    } catch (cause) {
      setError(cause.message);
      setSaving(false);
    }
  }

  return <section className="card settings-card">
    <Link className="back-link" to={backUrl}>{t("Back to settings")}</Link>
    <h1>{t("Change password")}</h1>
    <p className="muted">{t("Confirm your current password. Changing it signs you out on all devices.")}</p>
    <form className="stack" onSubmit={submit}>
      <label>{t("Current password")}<input name="current" type="password" autoComplete="current-password" required /></label>
      <label>{t("New password")}<input name="next" type="password" autoComplete="new-password" minLength={8} maxLength={128} required /></label>
      <label>{t("Confirm new password")}<input name="confirm" type="password" autoComplete="new-password" minLength={8} maxLength={128} required /></label>
      <ErrorText error={error} />
      <button className="btn primary" disabled={saving}>{t(saving ? 'Changing password…' : 'Change password & sign out')}</button>
    </form>
  </section>;
}
