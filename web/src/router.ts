import { createRouter, createWebHistory, type RouteRecordRaw } from 'vue-router'
import type { RecordKind } from './api/records'
import DocumentsTab from './views/DocumentsTab.vue'
import LoggedOutPage from './views/LoggedOutPage.vue'
import PursuitsTab from './views/PursuitsTab.vue'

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
  { name: 'documents', label: 'documents', to: '/documents/review' },
  { name: 'pursuits', label: 'pursuits', to: '/pursuits' },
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
  { path: '/', redirect: '/documents/review' },
  { path: '/documents', redirect: '/documents/review' },
  // Any name reaches the tab, and the service refuses one it does not hold.
  { path: '/documents/:name', component: DocumentsTab, meta: { tab: 'documents' } },
  recordRoute('pursuits'),
  recordRoute('piles'),
  recordRoute('cycles'),
  { path: '/logged-out', component: LoggedOutPage, meta: { public: true } },
  { path: '/:unknown(.*)*', redirect: '/documents/review' },
]

export const router = createRouter({ history: createWebHistory(), routes })
