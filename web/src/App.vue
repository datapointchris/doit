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
import { Refused, logOut } from './api/request'
import ActionButton from './components/ActionButton.vue'
import TabLinks from './components/TabLinks.vue'
import { anyUnsaved, forgetDrafts } from './documents/drafts'
import { TABS } from './router'

const route = useRoute()
const router = useRouter()

const tabs = computed(() =>
  TABS.map((tab) => ({ to: tab.to, label: tab.label, current: route.meta.tab === tab.name, testid: `tab-${tab.name}` })),
)

const loggingOut = ref(false)
const logoutRefusal = ref('')

async function logOutHere() {
  if (anyUnsaved.value && !window.confirm('An edit here is not saved, and logging out drops it. Log out anyway?')) return
  loggingOut.value = true
  logoutRefusal.value = ''
  try {
    await logOut()
  } catch (error) {
    // An ended login and a store that could not delete the row both leave the
    // cookie cleared, so this browser is logged out either way.
    if (!(error instanceof Refused) || ![401, 503].includes(error.status)) {
      logoutRefusal.value = error instanceof Error ? error.message : String(error)
      loggingOut.value = false
      return
    }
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
