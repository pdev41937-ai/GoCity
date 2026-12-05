import { api, HOSTED_DEMO } from '../api';

export type Role = 'user' | 'driver';
export type Language = 'en' | 'hi' | 'gu';

export type Account = {
  id: number;
  name: string;
  phone: string;
  email: string | null;
  role: Role | 'admin';
  language: Language | null;
  photo_url: string | null;
  phone_verified: boolean;
};

type AuthOptions = {
  mobile_auth?: 'legacy' | 'pilot' | 'sms';
  mobile_sms_available?: boolean;
  mobile_demo?: boolean;
  mobile_sms_error?: string | null;
  email_otp: boolean;
  sms_otp: boolean;
  email_registration_required: boolean;
};

type Challenge = {
  challenge_id: string;
  resend_after_seconds: number;
};

export type Session = { access_token: string; user: Account };
type RegistrationProof = { registration_token: string };
export type MobileFlow = 'sign-in' | 'enroll';

export function internationalPhone(phone: string): string {
  if (phone.startsWith('+')) return phone;
  return phone.length === 12 && phone.startsWith('91') ? `+${phone}` : `+91${phone}`;
}

const path = (flow: MobileFlow) => flow === 'enroll' ? '/api/auth/mobile/enroll' : '/api/auth/mobile';

export function getAuthOptions(): Promise<AuthOptions> {
  return api('/api/auth/options', { token: null, cache: 'no-store' });
}

export function requestCode(flow: MobileFlow, phone: string, role?: Role): Promise<Challenge> {
  return api(`${path(flow)}/request`, {
    method: 'POST', body: role ? { phone, role } : { phone }, ...(flow === 'sign-in' ? { token: null } : {}),
  });
}

export function verifySignIn(challengeId: string, otp: string): Promise<Session | RegistrationProof> {
  return api(`${path('sign-in')}/verify`, {
    method: 'POST', body: { challenge_id: challengeId, otp }, token: null,
  });
}

export function verifyEnrollment(challengeId: string, otp: string): Promise<Session | Account> {
  return api(`${path('enroll')}/verify`, {
    method: 'POST', body: { challenge_id: challengeId, otp },
  });
}

export function register(registrationToken: string, name: string, role: Role, language: Language): Promise<Session> {
  return api('/api/auth/mobile/register', {
    method: 'POST', body: { registration_token: registrationToken, name, role, language }, token: null,
  });
}

export async function driverSignInPath(token: string): Promise<string> {
  if (HOSTED_DEMO) return '/driver';
  try {
    const driver = await api<{ document_status: string }>('/api/drivers/me', {
      token, signal: AbortSignal.timeout?.(5000),
    });
    return driver.document_status === 'approved' ? '/driver' : '/driver/onboarding';
  } catch {
    // The dashboard can retry loading driver state without discarding the verified session.
    return '/driver/onboarding';
  }
}
