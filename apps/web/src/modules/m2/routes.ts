import { applyRoutes } from './apply.routes';
import { approvalRoutes } from './approval.routes';

export const m2Routes = [...applyRoutes, ...approvalRoutes];
