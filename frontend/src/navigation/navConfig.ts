import { IcExercise, IcReview, IcAudit, IcAdmin } from '../components/icons'

export interface NavItem {
  to: string
  label: string
  key: string
  icon: any
  description?: string
}

// Three surfaces. Everything the product does is one of: look at a recording, decide what
// it shows, or check that the record of those decisions is intact.
export const PRIMARY_NAV: NavItem[] = [
  {
    to: '/',
    label: 'Exercises',
    key: 'exercises',
    icon: IcExercise,
    description: 'Imported recordings, and what each one contains',
  },
  {
    to: '/reviews',
    label: 'Reviews',
    key: 'reviews',
    icon: IcReview,
    description: 'Statements about an exercise, and the report they compile to',
  },
  {
    to: '/audit',
    label: 'Audit',
    key: 'audit',
    icon: IcAudit,
    description: 'The hash-chained record of who did what',
  },
]

export const ADMIN_NAV: NavItem & { allowedRoles: string[] } = {
  to: '/admin',
  label: 'Administration',
  key: 'admin',
  icon: IcAdmin,
  description: 'Accounts, roles and clearances',
  allowedRoles: ['platform_admin', 'org_admin', 'auditor'],
}

export function canAccessAdmin(role?: string | null): boolean {
  if (!role) return false
  return ADMIN_NAV.allowedRoles.includes(role)
}
