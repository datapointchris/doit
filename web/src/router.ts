import { createRouter, createWebHistory, type RouteRecordRaw } from 'vue-router'
import { isDocumentName } from './api/documents'
import DocumentsTab from './views/DocumentsTab.vue'
import LoggedOutPage from './views/LoggedOutPage.vue'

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
export const TABS = [{ name: 'documents', label: 'documents', to: '/documents/review' }] as const

const routes: RouteRecordRaw[] = [
  { path: '/', redirect: '/documents/review' },
  { path: '/documents', redirect: '/documents/review' },
  {
    path: '/documents/:name',
    component: DocumentsTab,
    meta: { tab: 'documents' },
    beforeEnter: (to) => (isDocumentName(String(to.params.name)) ? true : '/documents/review'),
  },
  { path: '/logged-out', component: LoggedOutPage, meta: { public: true } },
  { path: '/:unknown(.*)*', redirect: '/documents/review' },
]

export const router = createRouter({ history: createWebHistory(), routes })
