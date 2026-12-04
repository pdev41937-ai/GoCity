import { useRef, useState, type FormEvent } from 'react';
import { ArrowLeft, ArrowRight, Bike, Check, ShieldCheck, Smartphone, UserRound } from 'lucide-react';
import type { ReactNode } from 'react';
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

type Screen = 'phone' | 'otp' | 'profile';
type MobileRoute = { screen: Screen; basePath: string; open: (screen: Screen) => void };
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
  const inlineOtp = Boolean(route && screen === 'otp');
  const seconds = useResendCountdown(screen === 'otp' ? challenge?.resendAt : undefined);

  async function sendCode() {
    const next = await requestCode(flow, phone);
    setOtp('');
    setDigits(emptyCode());
    setChallenge({ id: next.challenge_id, resendAt: Date.now() + next.resend_after_seconds * 1000 });
    setRegistrationToken(undefined);
    if (screen === 'phone') route?.open('otp');
  }

  async function run(action: () => Promise<void>) {
    if (pending.current || !available) return;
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

  function changePhone() {
    setError('');
    setOtp('');
    setChallenge(undefined);
    setRegistrationToken(undefined);
    route?.open('phone');
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void run(async () => {
      if (screen === 'phone') return sendCode();
      if (screen === 'profile' && registrationToken) {
        await onSession(await register(registrationToken, name, lockRole ? role : accountRole, language));
        return;
      }
      if (!challenge) return;
      if (route) {
        const result = await verifySignIn(challenge.id, digits.join(''));
        if ('access_token' in result) await onSession(result);
        else {
          setRegistrationToken(result.registration_token);
          route.open('profile');
        }
      } else {
        const result = await verifyEnrollment(challenge.id, otp);
        if ('access_token' in result) await onSession(result);
        else {
          setVerified(true);
          onVerified?.();
        }
      }
    });
  }

  if (verified) return <p className="notice" role="status">{t('Mobile number verified.')}</p>;
  if (route && ((screen === 'otp' && !challenge) || (screen === 'profile' && !registrationToken))) {
    return <Navigate to={route.basePath} replace />;
  }

  const action = screen === 'phone' ? (route ? 'Send OTP' : 'Continue with OTP')
    : screen === 'otp' ? (route ? 'Verify & Continue' : 'Verify and Continue') : 'Create account';

  return <>
    {route && <MobileHeading screen={screen === 'profile' ? 'profile' : 'phone'} role={role} />}
    {!route && screen === 'otp' && <p>{t('Enter the 6-digit code for +91 {phone}.', { phone })}</p>}
    <form key={`form-${screen}`} className="stack" onSubmit={submit} aria-busy={busy}>
      {(screen === 'phone' || inlineOtp) && <label>{t(route ? 'Phone Number' : 'Mobile number')}
        <span className="input-group"><span className="mobile-country" aria-label={t('India country code')}>
          {route && <span className="mobile-flag" aria-hidden="true" />}+91
        </span>
          <input type="tel" inputMode="numeric" autoComplete="tel-national" required pattern="[6-9][0-9]{9}"
            title={t('Enter a 10-digit Indian mobile number.')} value={phone} disabled={busy || inlineOtp}
            placeholder={route ? t('Enter your phone number') : undefined}
            onChange={event => setPhone(nationalNumber(event.target.value))} />
        </span>
      </label>}
      {route && screen !== 'profile' && <div className="mobile-otp-panel">
        <p className="mobile-otp-title">{t(inlineOtp ? 'Enter the 6-digit verification code' : 'Verification code')}</p>
        {inlineOtp && <p className="mobile-masked-phone" dir="ltr">+91 •••••• {phone.slice(-4)}</p>}
        <OtpInput key={inlineOtp ? challenge?.id : 'pending'} value={inlineOtp ? digits : emptyCode()}
          disabled={!inlineOtp || busy || !available} onChange={setDigits} />
      </div>}
      {screen === 'otp' && !route && <label>
        {t('Verification code')}
        <input autoFocus inputMode="numeric" autoComplete="one-time-code" required pattern="[0-9]{6}"
          value={otp} disabled={busy}
          onChange={event => setOtp(event.target.value.replace(/[^0-9]/g, '').slice(0, 6))} />
      </label>}
      {screen === 'profile' && <>
        <label>{t('Full name')}<input autoFocus autoComplete="name" required minLength={2} maxLength={100}
          value={name} disabled={busy} onChange={event => setName(event.target.value)} /></label>
        {!lockRole && <label>{t('Account type')}<select value={accountRole} disabled={busy}
          onChange={event => setAccountRole(event.target.value === 'driver' ? 'driver' : 'user')}>
          <option value="user">{t('Rider')}</option>
          <option value="driver">{t('Driver')}</option>
        </select></label>}
      </>}
      {!available && (availabilityStatus ?? <p className="error" role="alert">
        {t('SMS sign-in is currently unavailable. Contact GoCity support.')}
      </p>)}
      {available && error && <p className="error" role="alert">{t(error)}</p>}
      <button className="btn primary wide" disabled={busy || !available}>
        {t(busy ? 'Please wait…' : action)}{route && <ArrowRight aria-hidden="true" />}
      </button>
    </form>
    {route && screen === 'phone' && <p className="mobile-security">
      <ShieldCheck aria-hidden="true" />{t('Your number is safe with us. We’ll only use it for login and account-related updates.')}
    </p>}
    {screen !== 'phone' && <div className="auth-help">
      {screen === 'otp' && <button type="button" className="text-btn" disabled={seconds > 0 || busy || !available}
        onClick={() => void run(sendCode)}>{seconds ? t('Resend OTP in {seconds}s', { seconds }) : t('Resend OTP')}</button>}
      <button type="button" className="text-btn" disabled={busy} onClick={changePhone}>{t('Change mobile number')}</button>
    </div>}
  </>;
}

function MobileHeading({ screen, role }: { screen: 'phone' | 'profile'; role: Role }) {
  const t = useLocale();
  const Icon = screen === 'profile' ? Smartphone : role === 'driver' ? Bike : UserRound;
  const roleName = t(role === 'driver' ? 'Rider' : 'User');
  const [beforeRole, afterRole] = t('Login as {role}').split('{role}');

  return <header className="mobile-auth-heading">
    <span className="mobile-auth-badge" aria-hidden="true">
      <Icon className={Icon === UserRound ? 'mobile-user-icon' : undefined} /><Check />
    </span>
    <h1 id="mobile-auth-title">{screen === 'phone' ? <>{beforeRole}<span>{roleName}</span>{afterRole}</>
      : t('Create your account')}</h1>
    <p>{t(screen === 'phone' ? 'Enter your phone number to continue'
      : 'Your mobile code was verified. Enter your name to continue.')}</p>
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
  const screen = pathname.endsWith('/verify') ? 'otp' : pathname.endsWith('/profile') ? 'profile' : 'phone';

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
        {screen === 'phone' && alternativeSignIn && <div className="auth-help">{alternativeSignIn}</div>}
      </section>
    </div>
    <CityScene vehicle={props.role === 'driver' ? 'rider' : 'car'} />
  </main>;
}
