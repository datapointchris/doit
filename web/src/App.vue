<template>
  <div class="shell">
    <header class="shell__header">
      <RouterLink
        to="/"
        class="shell__wordmark">
        doit
      </RouterLink>
      <template v-if="!route.meta.public">
        <TabLinks
          :links="tabs"
          label="doit's tabs"
          size="shell" />
        <div class="shell__account">
          <span
            v-if="logoutRefusal"
            class="shell__refusal"
            role="alert">
            {{ logoutRefusal }}
          </span>
          <ActionButton
            data-testid="logout-button"
            :busy="loggingOut"
            @click="logOutHere">
            log out
          </ActionButton>
        </div>
      </template>
    </header>
    <main class="shell__main">
      <RouterView />
    </main>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { logOut } from './api/request'
import ActionButton from './components/ActionButton.vue'
import TabLinks from './components/TabLinks.vue'
import { anyUnsaved, forgetDrafts } from './documents/drafts'
import { TABS } from './router'

const route = useRoute()
const router = useRouter()

const tabs = computed(() =>
  TABS.map((tab) => ({ to: tab.to, label: tab.label, current: route.meta.tab === tab.name, testid: `tab-${tab.name}` })),
)

const LOGOUT_INCOMPLETE = 'Logging out did not complete, so this browser may still hold its session. Reload the page, then log out again.'

const loggingOut = ref(false)
const logoutRefusal = ref('')

async function logOutHere() {
  if (anyUnsaved.value && !window.confirm('An edit here is not saved, and logging out drops it. Log out anyway?')) return
  loggingOut.value = true
  logoutRefusal.value = ''
  // Only the service's 204 says the session is gone. A 401 or a 503 may come
  // from a portal or a proxy in front of it, which cleared nothing. The
  // service's own 503 clears the cookie, so the next try answers 204.
  try {
    await logOut()
  } catch {
    logoutRefusal.value = LOGOUT_INCOMPLETE
    loggingOut.value = false
    return
  }
  forgetDrafts()
  loggingOut.value = false
  await router.push('/logged-out')
}

function keepUnsavedEdits(event: BeforeUnloadEvent) {
  if (anyUnsaved.value) event.preventDefault()
}

onMounted(() => window.addEventListener('beforeunload', keepUnsavedEdits))
onBeforeUnmount(() => window.removeEventListener('beforeunload', keepUnsavedEdits))
</script>

<style scoped>
.shell {
  min-height: 100vh;
}

.shell__header {
  display: flex;
  align-items: baseline;
  gap: var(--space-6);
  padding: var(--space-4) var(--space-6);
  border-bottom: 1px solid var(--rule);
  background: var(--paper-raised);
}

.shell__wordmark {
  font-family: var(--font-text);
  font-size: var(--size-title);
  font-weight: 700;
  color: var(--ink);
  text-decoration: none;
  letter-spacing: -0.01em;
}

.shell__account {
  margin-left: auto;
  display: flex;
  gap: var(--space-3);
  align-items: baseline;
}

.shell__refusal {
  color: var(--refusal);
  font-size: var(--size-small);
}

.shell__main {
  max-width: 82rem;
  margin: 0 auto;
  padding: var(--space-5) var(--space-6);
}
</style>
