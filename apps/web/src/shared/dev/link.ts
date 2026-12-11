export const demoAccountsLink = import.meta.env.MODE === 'staging'
  ? { label: '切换演示账号', to: '/test' }
  : undefined;
