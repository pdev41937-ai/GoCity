import { useRef, useState, type FormEvent, type ReactNode } from 'react';
import { ArrowLeft, ArrowRight, Bike, Check, ShieldCheck, Smartphone, UserRound } from 'lucide-react';
import { Navigate, useLocation, useNavigate } from 'react-router-dom';
import { useResendCountdown } from '../Auth';
import { paperPlaneLogo } from '../brand';
import { useLocale } from '../locale';
import { CityScene } from '../roles/CityScene';
import { OtpInput, emptyCode } from './OtpInput';
import { PhoneField, readPhone, validMobile, type PhoneInput } from './PhoneField';
import {
  register, requestCode, verifyEnrollment, verifySignIn,
  type Language, type MobileFlow, type Role, type Session,
} from './mobile';
import './mobile-auth.css';

type Screen = 'phone' | 'otp' | 'profile';
type MobileRoute = { screen: Screen; basePath: string; open: (screen: Screen) => void };

type FormProps = {
  flow: MobileFlow;
  available: boolean;
  role?: Role;
  lockRole?: boolean;
  language?: Language;
  initialPhone?: string;
  demo?: boolean;
  availabilityStatus?: ReactNode;
  onSession: (session: Session) => void | Promise<void>;
  onVerified?: () => void;
  route?: MobileRoute;
};

export function MobileForm({
  flow, available, role = 'user', lockRole = false, language = 'en', initialPhone = '',
  demo = false, availabilityStatus, onSession, onVerified, route,
}: FormProps) {
  const t = useLocale();
  const [challenge, setChallenge] = useState<{ id: string; resendAt: number; maskedPhone: string }>();
  const [registrationToken, setRegistrationToken] = useState<string>();
  const [verified, setVerified] = useState(false);
  const [phone, setPhone] = useState(() => readPhone(initialPhone));
  const [digits, setDigits] = useState(emptyCode);
  const [name, setName] = useState('');
  const [accountRole, setAccountRole] = useState<Role>(role);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const pending = useRef(false);
  const screen = route?.screen ?? (challenge ? 'otp' : 'phone');
  const isOtpStep = screen === 'otp';
  const number = validMobile(phone);
  const code = digits.join('');
  const seconds = useResendCountdown(isOtpStep ? challenge?.resendAt : undefined);

  function clearCode() {
    setDigits(emptyCode());
    setRegistrationToken(undefined);
  }

  async function sendCode() {
    if (!available || !number) return;
    const next = await requestCode(flow, number.number, lockRole ? role : undefined);
    clearCode();
    setChallenge({
      id: next.challenge_id,
      resendAt: Date.now() + next.resend_after_seconds * 1000,
      maskedPhone: `+${number.countryCallingCode} •••• ${number.nationalNumber.slice(-4)}`,
    });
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

  function editPhone(value: PhoneInput) {
    if (value.country === phone.country && value.text === phone.text) return;
    clearChallenge();
    setPhone(value);
  }

  function changePhone() {
    clearChallenge();
    route?.open('phone');
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void run(async () => {
      if (screen === 'phone') return sendCode();
      if (screen === 'profile') {
        if (registrationToken && name.trim().length >= 2) {
          await onSession(await register(registrationToken, name.trim(), lockRole ? role : accountRole, language));
        }
        return;
      }
      if (!challenge || code.length !== 6) return;
      if (route) {
        if (registrationToken) return route.open('profile');
        const result = await verifySignIn(challenge.id, code);
        if ('access_token' in result) return onSession(result);
        setRegistrationToken(result.registration_token);
        route.open('profile');
        return;
      }
      const result = await verifyEnrollment(challenge.id, code);
      if ('access_token' in result) return onSession(result);
      setVerified(true);
      onVerified?.();
    });
  }

  if (verified) return <p className="notice" role="status">{t('Mobile number verified.')}</p>;
  if (route && ((isOtpStep && !challenge) || (screen === 'profile' && !registrationToken))) {
    return <Navigate to={route.basePath} replace />;
  }

  const action = screen === 'phone' ? 'Send OTP' : isOtpStep ? 'Verify & Continue' : 'Create account';
  const canSubmit = screen === 'phone' ? available && Boolean(number)
    : isOtpStep ? code.length === 6 : name.trim().length >= 2;

  return <>
    {demo && <p className="mobile-demo-mode">{t('Demo Mode')}</p>}
    {route && <MobileHeading role={role} screen={screen} />}
    <form key={`form-${screen}`} className="stack" onSubmit={submit} aria-busy={busy}>
      {screen === 'phone' && <PhoneField value={phone} valid={Boolean(number)} disabled={busy} onChange={editPhone} />}
      {isOtpStep && challenge && <div className="mobile-otp-panel">
        <p className="mobile-otp-title">{t('Enter the 6-digit verification code')}</p>
        <p className="mobile-masked-phone" dir="ltr">{challenge.maskedPhone}</p>
        <OtpInput key={challenge.resendAt} value={digits} disabled={busy} onChange={value => {
          setDigits(value);
          setError('');
        }} />
      </div>}
      {screen === 'profile' && <label>{t('Full name')}
        <input autoComplete="name" required minLength={2} maxLength={100} pattern=".*\S.*\S.*"
          value={name} disabled={busy} onChange={event => setName(event.target.value)} />
      </label>}
      {screen === 'profile' && !lockRole && <label>{t('Account type')}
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
      <button className="btn primary wide" disabled={busy || !canSubmit}>
        {t(busy ? 'Please wait…' : action)}{route && <ArrowRight aria-hidden="true" />}
      </button>
    </form>
    {route && screen === 'phone' && <p className="mobile-security">
      <ShieldCheck aria-hidden="true" />{t('Your number is safe with us. We’ll only use it for login and account-related updates.')}
    </p>}
    {screen !== 'phone' && <div className="auth-help">
      {isOtpStep && <button type="button" className="text-btn" disabled={seconds > 0 || busy || !available}
        onClick={() => void run(sendCode)}>{seconds ? t('Resend OTP in {seconds}s', { seconds }) : t('Resend OTP')}</button>}
      <button type="button" className="text-btn" disabled={busy} onClick={changePhone}>{t('Change mobile number')}</button>
    </div>}
  </>;
}

function MobileHeading({ role, screen }: { role: Role; screen: Screen }) {
  const t = useLocale();
  const Icon = screen === 'otp' ? Smartphone : role === 'driver' ? Bike : UserRound;
  const roleName = t(role === 'driver' ? 'Rider' : 'User');
  const [beforeRole, afterRole] = t('Login as {role}').split('{role}');

  return <header className="mobile-auth-heading">
    <span className="mobile-auth-badge" aria-hidden="true">
      <Icon className={Icon === UserRound ? 'mobile-user-icon' : undefined} /><Check />
    </span>
    <h1 id="mobile-auth-title">{screen === 'phone' ? <>{beforeRole}<span>{roleName}</span>{afterRole}</>
      : t(screen === 'otp' ? 'Verify your mobile number' : 'Create your account')}</h1>
    {screen === 'phone' && <p>{t('Enter your phone number to continue')}</p>}
  </header>;
}

type ScreenProps = Omit<FormProps, 'flow' | 'route'> & {
  basePath: string;
  onBack: () => void;
};

export function MobileAuth({ basePath, onBack, ...props }: ScreenProps) {
  const t = useLocale();
  const { pathname } = useLocation();
  const navigate = useNavigate();
  const screen = pathname === `${basePath}/verify` ? 'otp' : pathname === `${basePath}/profile` ? 'profile' : 'phone';

  function open(next: Screen) {
    const suffix = next === 'otp' ? '/verify' : next === 'profile' ? '/profile' : '';
    navigate(basePath + suffix, { replace: screen !== 'phone' });
  }

  return <main className="mobile-auth">
    <div className="mobile-auth-content">
      <button type="button" className="back-link" onClick={screen === 'phone' ? onBack : () => open('phone')}>
        <ArrowLeft size={17} aria-hidden="true" />{t('Back')}
      </button>
      <img className="role-header-logo" src={paperPlaneLogo} alt="GoCity Cruiser" width={339} height={255} />
      <section className="mobile-auth-panel" aria-labelledby="mobile-auth-title">
        <MobileForm {...props} flow="sign-in" route={{ screen, basePath, open }} />
      </section>
    </div>
    <CityScene vehicle={props.role === 'driver' ? 'rider' : 'car'} />
  </main>;
}
