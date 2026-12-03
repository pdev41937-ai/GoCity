import { useState, type FormEvent } from 'react';
import { AuthLayout, useResendCountdown } from '../Auth';
import { useLocale } from '../locale';
import {
  register, requestCode, verifyEnrollment, verifySignIn,
  type Language, type MobileFlow, type Role, type Session,
} from './mobile';

type Step =
  | { kind: 'phone' }
  | { kind: 'otp'; challengeId: string; resendAt: number }
  | { kind: 'profile'; registrationToken: string }
  | { kind: 'verified' };

type FormProps = {
  flow: MobileFlow;
  available: boolean;
  role?: Role;
  lockRole?: boolean;
  language?: Language;
  initialPhone?: string;
  unavailableMessage?: string;
  onSession: (session: Session) => void | Promise<void>;
  onVerified?: () => void;
};

const phoneStep: Step = { kind: 'phone' };
const mobilePattern = '[6-9][0-9]{9}';

function nationalNumber(value: string): string {
  const digits = value.replace(/[^0-9]/g, '');
  return digits.length === 12 && digits.startsWith('91') ? digits.slice(2) : digits.slice(0, 16);
}

export function MobileForm({
  flow, available, role = 'user', lockRole = false, language = 'en', initialPhone = '',
  unavailableMessage = 'SMS sign-in requires a configured Twilio Verify service. Contact GoCity support.',
  onSession, onVerified,
}: FormProps) {
  const t = useLocale();
  const [step, setStep] = useState<Step>(phoneStep);
  const [phone, setPhone] = useState(() => nationalNumber(initialPhone));
  const [otp, setOtp] = useState('');
  const [name, setName] = useState('');
  const [accountRole, setAccountRole] = useState<Role>(role);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const seconds = useResendCountdown(step.kind === 'otp' ? step.resendAt : undefined);

  async function sendCode() {
    const challenge = await requestCode(flow, phone);
    setOtp('');
    setStep({
      kind: 'otp', challengeId: challenge.challenge_id,
      resendAt: Date.now() + challenge.resend_after_seconds * 1000,
    });
  }

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError('');
    try {
      await action();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Something went wrong. Try again.');
    } finally {
      setBusy(false);
    }
  }

  function changePhone() {
    setError('');
    setOtp('');
    setStep(phoneStep);
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void run(async () => {
      if (step.kind === 'phone') return sendCode();
      if (step.kind === 'profile') {
        await onSession(await register(step.registrationToken, name, lockRole ? role : accountRole, language));
      }
      if (step.kind === 'otp' && flow === 'sign-in') {
        const result = await verifySignIn(step.challengeId, otp);
        if ('access_token' in result) await onSession(result);
        else setStep({ kind: 'profile', registrationToken: result.registration_token });
      }
      if (step.kind === 'otp' && flow === 'enroll') {
        const result = await verifyEnrollment(step.challengeId, otp);
        if ('access_token' in result) await onSession(result);
        else {
          setStep({ kind: 'verified' });
          onVerified?.();
        }
      }
    });
  }

  if (step.kind === 'verified') return <p className="notice" role="status">{t('Mobile number verified.')}</p>;

  const heading = step.kind === 'phone' ? 'Enter your mobile number'
    : step.kind === 'otp' ? 'Verify your number' : 'Create your account';
  const action = step.kind === 'phone' ? 'Continue with OTP'
    : step.kind === 'otp' ? 'Verify and Continue' : 'Create account';

  return <>
    {flow === 'sign-in' && <h1>{t(heading)}</h1>}
    {lockRole && step.kind !== 'otp' && <p>{t(role === 'driver' ? 'Continue as Rider' : 'Continue as User')}</p>}
    {step.kind === 'otp' && <p>{t('Enter the 6-digit code for +91 {phone}.', { phone })}</p>}
    <form className="stack" onSubmit={submit} aria-busy={busy}>
      {step.kind === 'phone' && <label>{t('Mobile number')}
        <span className="input-group"><span aria-label={t('India country code')}>+91</span>
          <input type="tel" inputMode="numeric" autoComplete="tel-national" required pattern={mobilePattern}
            title={t('Enter a 10-digit Indian mobile number.')} value={phone} disabled={busy}
            onChange={event => setPhone(nationalNumber(event.target.value))} />
        </span>
      </label>}
      {step.kind === 'otp' && <label>{t('Verification code')}
        <input autoFocus key="otp" inputMode="numeric" autoComplete="one-time-code" required pattern="[0-9]{6}"
          value={otp} disabled={busy}
          onChange={event => setOtp(event.target.value.replace(/[^0-9]/g, '').slice(0, 6))} />
      </label>}
      {step.kind === 'profile' && <>
        <label>{t('Full name')}<input autoFocus autoComplete="name" required minLength={2} maxLength={100}
          value={name} disabled={busy} onChange={event => setName(event.target.value)} /></label>
        {!lockRole && <label>{t('Account type')}<select value={accountRole} disabled={busy}
          onChange={event => setAccountRole(event.target.value === 'driver' ? 'driver' : 'user')}>
          <option value="user">{t('Rider')}</option>
          <option value="driver">{t('Driver')}</option>
        </select></label>}
      </>}
      {!available && <p className="error" role="alert">{t(unavailableMessage)}</p>}
      {available && error && <p className="error" role="alert">{t(error)}</p>}
      <button className="btn primary wide" disabled={busy || !available}>{t(busy ? 'Please wait…' : action)}</button>
    </form>
    {step.kind === 'otp' && <div className="auth-help">
      <button type="button" className="text-btn" disabled={seconds > 0 || busy || !available}
        onClick={() => void run(sendCode)}>{seconds ? t('Resend OTP in {seconds}s', { seconds }) : t('Resend OTP')}</button>
      <button type="button" className="text-btn" disabled={busy} onClick={changePhone}>{t('Change mobile number')}</button>
    </div>}
    {step.kind === 'profile' && <div className="auth-help">
      <button type="button" className="text-btn" disabled={busy} onClick={changePhone}>{t('Change mobile number')}</button>
    </div>}
  </>;
}

type ScreenProps = Omit<FormProps, 'flow'> & { onBack: () => void };

export function MobileAuth({ onBack, ...props }: ScreenProps) {
  return <AuthLayout onBack={onBack}><MobileForm {...props} flow="sign-in" /></AuthLayout>;
}
