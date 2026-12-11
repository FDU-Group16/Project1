export const demoAccountsLink = (import.meta.env.MODE === 'staging' || import.meta.env.MODE === 'sandbox')
  ? { label: '切换演示账号', href: '/test' }
  : undefined;
