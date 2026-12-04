import type { Role } from '../auth/mobile';

export const roleLoginPath: Record<Role, string> = {
  user: '/login/user',
  driver: '/login/rider',
};

export function roleForLoginPath(pathname: string): Role | undefined {
  if (pathname === roleLoginPath.user) return 'user';
  if (pathname === roleLoginPath.driver) return 'driver';
}

export function mobileAuthBasePath(pathname: string): string {
  return pathname.replace(/^(\/(?:login(?:\/(?:user|rider))?|mobile-login))\/(?:verify|profile)$/, '$1');
}
