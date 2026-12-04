import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import RainVerificationView from '@/views/RainVerificationView.vue'
import RiskDashboard from '@/views/RiskDashboard.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    { path: '/risk', name: 'risk', component: RiskDashboard },
    { path: '/rain-verification', name: 'rain-verification', component: RainVerificationView },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router