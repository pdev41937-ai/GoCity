import type { Role } from '../auth/mobile';

export const roleLoginPath: Record<Role, string> = {
  user: '/login/user',
  driver: '/login/rider',
};

export function roleForLoginPath(pathname: string): Role | undefined {
  if (pathname === roleLoginPath.user) return 'user';
  if (pathname === roleLoginPath.driver) return 'driver';
}
