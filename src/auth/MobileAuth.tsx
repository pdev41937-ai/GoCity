import { useRef, useState, type FormEvent, type ReactNode } from 'react';
import { ArrowLeft, ArrowRight, Bike, Check, ShieldCheck, UserRound } from 'lucide-react';
import { Navigate, useLocation, useNavigate } from 'react-router-dom';
import { useResendCountdown } from '../Auth';
import { paperPlaneLogo } from '../brand';
import { useLocale } from '../locale';
import { CityScene } from '../roles/CityScene';
import { OtpInput, emptyCode } from './OtpInput';
import {
  register, requestCode, verifyEnrollment, verifySignIn,
  type Language, type MobileFlow, type Role, type Session,
} from './mobile';
import './mobile-auth.css';

type Screen = 'phone' | 'otp';
type MobileRoute = { screen: Screen; basePath: string; open: (screen: Screen) => void };
const blankOtp = emptyCode();

type FormProps = {
  flow: MobileFlow;
  available: boolean;
  role?: Role;
  lockRole?: boolean;
  language?: Language;
  initialPhone?: string;
  availabilityStatus?: ReactNode;
  onSession: (session: Session) => void | Promise<void>;
  onVerified?: () => void;
  route?: MobileRoute;
};

function nationalNumber(value: string): string {
  const digits = value.replace(/[^0-9]/g, '');
  return digits.length === 12 && digits.startsWith('91') ? digits.slice(2) : digits.slice(0, 16);
}

export function MobileForm({
  flow, available, role = 'user', lockRole = false, language = 'en', initialPhone = '',
  availabilityStatus, onSession, onVerified, route,
}: FormProps) {
  const t = useLocale();
  const [challenge, setChallenge] = useState<{ id: string; resendAt: number }>();
  const [registrationToken, setRegistrationToken] = useState<string>();
  const [verified, setVerified] = useState(false);
  const [phone, setPhone] = useState(() => nationalNumber(initialPhone));
  const [otp, setOtp] = useState('');
  const [digits, setDigits] = useState(emptyCode);
  const [name, setName] = useState('');
  const [accountRole, setAccountRole] = useState<Role>(role);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const pending = useRef(false);
  const screen = route?.screen ?? (challenge ? 'otp' : 'phone');
  const isOtpStep = screen === 'otp';
  const seconds = useResendCountdown(isOtpStep ? challenge?.resendAt : undefined);

  function clearCode() {
    setOtp('');
    setDigits(blankOtp);
    setRegistrationToken(undefined);
  }

  async function sendCode() {
    if (!available) return;
    const next = await requestCode(flow, phone);
    clearCode();
    setChallenge({ id: next.challenge_id, resendAt: Date.now() + next.resend_after_seconds * 1000 });
    if (!isOtpStep) route?.open('otp');
  }

  async function run(action: () => Promise<void>) {
    if (pending.current) return;
    pending.current = true;
    setBusy(true);
    setError('');
    try {
      await action();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Something went wrong. Try again.');
    } finally {
      pending.current = false;
      setBusy(false);
    }
  }

  function clearChallenge() {
    setError('');
    setChallenge(undefined);
    clearCode();
  }

  function editPhone(value: string) {
    const number = nationalNumber(value);
    if (number === phone) return;
    clearChallenge();
    setPhone(number);
  }

  function changePhone() {
    clearChallenge();
    route?.open('phone');
  }

  async function completeSignIn(challengeId: string) {
    let token = registrationToken;
    if (!token) {
      const result = await verifySignIn(challengeId, digits.join(''));
      if ('access_token' in result) return onSession(result);
      token = result.registration_token;
      setRegistrationToken(token);
    }
    return onSession(await register(token, name.trim(), lockRole ? role : accountRole, language));
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void run(async () => {
      if (!isOtpStep) return sendCode();
      if (!challenge) return;
      if (route) return completeSignIn(challenge.id);

      const result = await verifyEnrollment(challenge.id, otp);
      if ('access_token' in result) return onSession(result);
      setVerified(true);
      onVerified?.();
    });
  }

  if (verified) return <p className="notice" role="status">{t('Mobile number verified.')}</p>;
  if (route && screen === 'otp' && !challenge) {
    return <Navigate to={route.basePath} replace />;
  }

  const action = screen === 'phone' ? (route ? 'Send OTP' : 'Continue with OTP')
    : route ? 'Next' : 'Verify and Continue';

  return <>
    {route && <MobileHeading role={role} />}
    {!route && screen === 'otp' && <p>{t('Enter the 6-digit code for +91 {phone}.', { phone })}</p>}
    <form key={`form-${screen}`} className="stack" onSubmit={submit} aria-busy={busy}>
      {route && <label>{t('Full name')}
        <input autoComplete="name" required minLength={2} maxLength={100} pattern=".*\S.*\S.*"
          value={name} disabled={busy} onChange={event => setName(event.target.value)} />
      </label>}
      {(!isOtpStep || route) && <label>{t(route ? 'Phone Number' : 'Mobile number')}
        <span className="input-group"><span className="mobile-country" aria-label={t('India country code')}>
          {route && <span className="mobile-flag" aria-hidden="true" />}+91
        </span>
          <input type="tel" inputMode="numeric" autoComplete="tel-national" required pattern="[6-9][0-9]{9}"
            title={t('Enter a 10-digit Indian mobile number.')} value={phone} disabled={busy || isOtpStep}
            placeholder={route ? t('Enter your phone number') : undefined}
            onChange={event => editPhone(event.target.value)} />
        </span>
      </label>}
      {route && <div className="mobile-otp-panel">
        <p className="mobile-otp-title">{t(isOtpStep ? 'Enter the 6-digit verification code' : 'Verification code')}</p>
        {isOtpStep && <p className="mobile-masked-phone" dir="ltr">+91 •••••• {phone.slice(-4)}</p>}
        <OtpInput key={isOtpStep ? challenge?.id : 'pending'} value={isOtpStep ? digits : blankOtp}
          disabled={!isOtpStep || busy || Boolean(registrationToken)} onChange={setDigits} />
      </div>}
      {screen === 'otp' && !route && <label>
        {t('Verification code')}
        <input autoFocus inputMode="numeric" autoComplete="one-time-code" required pattern="[0-9]{6}"
          value={otp} disabled={busy}
          onChange={event => setOtp(event.target.value.replace(/[^0-9]/g, '').slice(0, 6))} />
      </label>}
      {route && isOtpStep && !lockRole && <label>{t('Account type')}
        <select value={accountRole} disabled={busy}
          onChange={event => setAccountRole(event.target.value === 'driver' ? 'driver' : 'user')}>
          <option value="user">{t('User')}</option>
          <option value="driver">{t('Rider')}</option>
        </select>
      </label>}
      {screen === 'phone' && !available && (availabilityStatus ?? <p className="error" role="alert">
        {t('SMS sign-in is currently unavailable. Contact GoCity support.')}
      </p>)}
      {error && <p className="error" role="alert">{t(error)}</p>}
      <button className="btn primary wide" disabled={busy || (screen === 'phone' && !available)}>
        {t(busy ? 'Please wait…' : action)}{route && <ArrowRight aria-hidden="true" />}
      </button>
    </form>
    {route && screen === 'phone' && <p className="mobile-security">
      <ShieldCheck aria-hidden="true" />{t('Your number is safe with us. We’ll only use it for login and account-related updates.')}
    </p>}
    {isOtpStep && <div className="auth-help">
      <button type="button" className="text-btn" disabled={seconds > 0 || busy || !available}
        onClick={() => void run(sendCode)}>{seconds ? t('Resend OTP in {seconds}s', { seconds }) : t('Resend OTP')}</button>
      <button type="button" className="text-btn" disabled={busy} onClick={changePhone}>{t('Change mobile number')}</button>
    </div>}
  </>;
}

function MobileHeading({ role }: { role: Role }) {
  const t = useLocale();
  const Icon = role === 'driver' ? Bike : UserRound;
  const roleName = t(role === 'driver' ? 'Rider' : 'User');
  const [beforeRole, afterRole] = t('Login as {role}').split('{role}');

  return <header className="mobile-auth-heading">
    <span className="mobile-auth-badge" aria-hidden="true">
      <Icon className={Icon === UserRound ? 'mobile-user-icon' : undefined} /><Check />
    </span>
    <h1 id="mobile-auth-title">{beforeRole}<span>{roleName}</span>{afterRole}</h1>
    <p>{t('Enter your phone number to continue')}</p>
  </header>;
}

type ScreenProps = Omit<FormProps, 'flow' | 'route'> & {
  basePath: string;
  onBack: () => void;
  alternativeSignIn?: ReactNode;
};

export function MobileAuth({ basePath, onBack, alternativeSignIn, ...props }: ScreenProps) {
  const t = useLocale();
  const { pathname } = useLocation();
  const navigate = useNavigate();
  const screen = pathname.endsWith('/verify') ? 'otp' : 'phone';

  function open(next: Screen) {
    const suffix = next === 'otp' ? '/verify' : '';
    navigate(basePath + suffix, { replace: screen !== 'phone' });
  }

  if (pathname === `${basePath}/profile`) return <Navigate to={basePath} replace />;

  return <main className="mobile-auth">
    <div className="mobile-auth-content">
      <button type="button" className="back-link" onClick={screen === 'phone' ? onBack : () => open('phone')}>
        <ArrowLeft size={17} aria-hidden="true" />{t('Back')}
      </button>
      <img className="role-header-logo" src={paperPlaneLogo} alt="GoCity Cruiser" width={339} height={255} />
      <section className="mobile-auth-panel" aria-labelledby="mobile-auth-title">
        <MobileForm {...props} flow="sign-in" route={{ screen, basePath, open }} />
        {screen === 'phone' && alternativeSignIn && <div className="auth-help">{alternativeSignIn}</div>}
      </section>
    </div>
    <CityScene vehicle={props.role === 'driver' ? 'rider' : 'car'} />
  </main>;
}
