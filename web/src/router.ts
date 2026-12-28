import { createRouter, createWebHistory, type RouteRecordRaw } from 'vue-router'
import type { RecordKind } from './api/records'
import DocumentsTab from './views/DocumentsTab.vue'
import GoalsTab from './views/GoalsTab.vue'
import HistoryTab from './views/HistoryTab.vue'
import LoggedOutPage from './views/LoggedOutPage.vue'
import PursuitsTab from './views/PursuitsTab.vue'
import ScenariosTab from './views/ScenariosTab.vue'
import WeekTab from './views/WeekTab.vue'

declare module 'vue-router' {
  interface RouteMeta {
    // The shell tab a route belongs to, as `TABS` names it.
    tab?: string
    // A route the page shows with no login, so it makes no read of the service.
    public?: boolean
  }
}

// The shell's tabs, in the order the header shows them. A tab is an entry here
// and at least one route whose `meta.tab` names it.
export const TABS = [
  { name: 'week', label: 'week', to: '/week' },
  { name: 'goals', label: 'goals', to: '/goals' },
  { name: 'pursuits', label: 'pursuits', to: '/pursuits' },
  { name: 'scenarios', label: 'scenarios', to: '/scenarios' },
  { name: 'history', label: 'history', to: '/history' },
  { name: 'documents', label: 'documents', to: '/documents/review' },
] as const

// Each kind's index adds a record of it, and each name under it edits one.
// Any name reaches the tab, and the tab says where the service holds none.
function recordRoute(kind: RecordKind): RouteRecordRaw {
  return {
    path: `/${kind}/:name?`,
    component: PursuitsTab,
    meta: { tab: 'pursuits' },
    props: (route) => ({ kind, name: typeof route.params.name === 'string' && route.params.name ? route.params.name : null }),
  }
}

const routes: RouteRecordRaw[] = [
  { path: '/', redirect: '/week' },
  { path: '/week', component: WeekTab, meta: { tab: 'week' } },
  // Any name reaches the tab, and the tab says where the service holds none.
  {
    path: '/goals/:name?',
    component: GoalsTab,
    meta: { tab: 'goals' },
    props: (route) => ({ name: typeof route.params.name === 'string' && route.params.name ? route.params.name : null }),
  },
  // The compare sits outside /scenarios/, so no word of the page's own takes a scenario's name.
  { path: '/compare-scenarios', component: ScenariosTab, meta: { tab: 'scenarios' }, props: { name: null, comparing: true } },
  // Any name reaches the tab, and the tab says where the service holds none.
  {
    path: '/scenarios/:name?',
    component: ScenariosTab,
    meta: { tab: 'scenarios' },
    props: (route) => ({
      name: typeof route.params.name === 'string' && route.params.name ? route.params.name : null,
      comparing: false,
    }),
  },
  { path: '/history', component: HistoryTab, meta: { tab: 'history' } },
  { path: '/documents', redirect: '/documents/review' },
  // Any name reaches the tab, and the service refuses one it does not hold.
  { path: '/documents/:name', component: DocumentsTab, meta: { tab: 'documents' } },
  recordRoute('pursuits'),
  recordRoute('piles'),
  recordRoute('cycles'),
  { path: '/logged-out', component: LoggedOutPage, meta: { public: true } },
  { path: '/:unknown(.*)*', redirect: '/week' },
]

export const router = createRouter({ history: createWebHistory(), routes })
