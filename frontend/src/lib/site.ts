/**
 * Confirmed public contact details, with build-time VITE_* overrides for deployments.
 * Unconfirmed legal and specialist contact details remain unset.
 */
const env = import.meta.env;
const value = (v: string | undefined) => (v && v.trim() ? v.trim() : null);

export const SITE = {
  operator: value(env.VITE_OPERATOR_NAME),          // registered legal name of the operating entity
  address: value(env.VITE_OPERATOR_ADDRESS) ?? 'Bengaluru',        // registered / office address
  supportEmail: value(env.VITE_SUPPORT_EMAIL) ?? 'contact@instella.cv',
  phone: value(env.VITE_SUPPORT_PHONE) ?? '9066869919',
  securityEmail: value(env.VITE_SECURITY_EMAIL),
  accessibilityEmail: value(env.VITE_ACCESSIBILITY_EMAIL),
};

export const PLACEHOLDER = (what: string) => `[To be configured: ${what}]`;
