/**
 * Role-Based Access Control Hooks
 *
 * Custom hooks for checking user roles and permissions
 * throughout the application.
 */

import { useMemo } from 'react';
import { useAuth } from './auth-context';
import {
  UserRole,
  roleHasPermission,
  roleAtLeast,
  getRoleDisplayName,
  getRoleBadgeColor,
} from './roles';

/**
 * Hook to get comprehensive role information for the current user
 *
 * @example
 * const { role, displayName, badgeColor, isAdmin } = useCurrentRole();
 */
export function useCurrentRole() {
  const { user } = useAuth();

  return useMemo(() => {
    const role = (user?.role?.toLowerCase() || '') as UserRole;

    return {
      role,
      displayName: getRoleDisplayName(role),
      badgeColor: getRoleBadgeColor(role),
      isAdmin: role === 'admin',
      isFaculty: role === 'faculty',
      isChair: role === 'chair',
      isDean: role === 'dean',
      isProc: role === 'proc',
      isChairOrAbove: roleAtLeast(role, 'chair'),
      isDeanOrAbove: roleAtLeast(role, 'dean'),
      canManageUsers: roleHasPermission(role, 'users.manage'),
      canValidate: roleHasPermission(role, 'validation.score'),
      canFundResources: roleHasPermission(role, 'resources.fund'),
      canViewAllReviews: roleHasPermission(role, 'reviews.view_all'),
    };
  }, [user?.role]);
}
