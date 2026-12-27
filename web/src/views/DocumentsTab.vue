<template>
  <section class="documents">
    <TabLinks
      :links="documentLinks"
      label="documents" />
    <NoticeLine
      v-if="listRefusal"
      kind="refusal">
      {{ listRefusal }}
    </NoticeLine>

    <div class="documents__body">
      <div class="documents__editor">
        <p
          v-if="draft"
          class="documents__loaded"
          data-testid="document-loaded">
          {{ loadedLine }}
        </p>
        <textarea
          v-if="draft"
          v-model="draft.text"
          class="documents__text"
          data-testid="document-text"
          :aria-label="`${name}, as YAML`"
          spellcheck="false"
          autocomplete="off"
          @keydown="saveOnShortcut"></textarea>
        <p
          v-else-if="!loadRefusal"
          class="documents__loading">
          Loading {{ name }}…
        </p>

        <div class="documents__actions">
          <ActionButton
            kind="primary"
            data-testid="document-save"
            :disabled="!unsaved"
            :busy="saving"
            @click="save">
            save
          </ActionButton>
          <NoticeLine
            v-if="notice"
            :kind="notice.kind">
            {{ notice.text }}
          </NoticeLine>
        </div>

        <NoticeLine
          v-if="loadRefusal"
          kind="refusal">
          {{ loadRefusal }}
        </NoticeLine>

        <div
          v-if="stored && draft"
          class="documents__stored"
          data-testid="document-stored">
          <h2>
            The stored text, saved by {{ stored.edited_by ?? 'nobody' }}
            {{ stored.valid_from ? `at ${when(stored.valid_from)}` : '' }}
          </h2>
          <p>What a save of your edit would change in it:</p>
          <TextDiff
            :lines="lineDiff(stored.text, draft.text)"
            label="the stored text against your edit" />
          <div class="documents__actions">
            <ActionButton
              data-testid="document-take-stored"
              @click="startFromStored">
              start from the stored text
            </ActionButton>
            <ActionButton
              data-testid="document-keep-edit"
              @click="keepEditOnStored">
              keep my edit on the stored version
            </ActionButton>
          </div>
        </div>
      </div>

      <aside
        class="documents__versions"
        aria-label="versions">
        <h2>versions</h2>
        <NoticeLine
          v-if="versionsRefusal"
          kind="refusal">
          The versions could not be read: {{ versionsRefusal }}
        </NoticeLine>
        <p
          v-else-if="versions === null"
          class="documents__hint">
          Reading the versions…
        </p>
        <p
          v-else-if="versions.length === 0"
          class="documents__hint">
          Nothing is saved yet.
        </p>
        <ol
          v-else
          class="documents__version-list">
          <li
            v-for="row in newestFirst"
            :key="row.number"
            class="documents__version"
            data-testid="document-version"
            :data-version="row.number">
            <span class="documents__version-number">v{{ row.number }}</span>
            <span class="documents__version-when">{{ when(row.version.valid_from) }}</span>
            <span class="documents__version-by">by {{ row.version.edited_by }}</span>
            <label class="documents__version-compare">
              <input
                type="checkbox"
                data-testid="version-compare"
                :checked="compared.includes(row.number)"
                @change="toggleCompared(row.number)" />
              compare
            </label>
          </li>
        </ol>
        <p
          v-if="versions && versions.length > 1 && compared.length < 2"
          class="documents__hint">
          Pick two versions to see what changed between them.
        </p>
        <template v-if="comparison">
          <h3>v{{ comparison.from }} → v{{ comparison.to }}</h3>
          <TextDiff
            :lines="comparison.lines"
            :label="`v${comparison.from} against v${comparison.to}`"
            data-testid="version-diff" />
        </template>
      </aside>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { documentVersions, listDocuments, loadDocument, saveDocument } from '../api/documents'
import type { DocumentName, DocumentSummary, DocumentVersion, LoadedDocument } from '../api/documents'
import { Refused } from '../api/request'
import ActionButton from '../components/ActionButton.vue'
import NoticeLine from '../components/NoticeLine.vue'
import TabLinks from '../components/TabLinks.vue'
import TextDiff from '../components/TextDiff.vue'
import { drafts, isUnsaved } from '../documents/drafts'
import { lineDiff } from '../documents/line-diff'

const route = useRoute()
const name = computed<DocumentName>(() => String(route.params.name))
const draft = computed(() => drafts[name.value])
const unsaved = computed(() => isUnsaved(name.value))

// The documents the service lists, which the links follow.
const listed = ref<DocumentSummary[]>([])
const listRefusal = ref('')

const documentLinks = computed(() =>
  listed.value.map(({ name: document }) => ({
    to: `/documents/${document}`,
    label: isUnsaved(document) ? `${document} •` : document,
    current: document === name.value,
    testid: `document-tab-${document}`,
  })),
)

// Null until a read of the current document's versions answers.
const versions = ref<DocumentVersion[] | null>(null)
const versionsRefusal = ref('')
const compared = ref<number[]>([])
const saving = ref(false)
const loadRefusal = ref('')
const notice = ref<{ kind: 'refusal' | 'saved' | 'note'; text: string } | null>(null)
// The text the service holds, read after a save it refused as stale.
const stored = ref<LoadedDocument | null>(null)

const timeFormat = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' })

function when(instant: string): string {
  return timeFormat.format(new Date(instant))
}

const loadedLine = computed(() => {
  const loaded = draft.value?.loaded
  if (!loaded) return ''
  if (!loaded.edited_by || !loaded.valid_from) return `${name.value} is not saved yet, so this is its template.`
  return `Loaded the version saved by ${loaded.edited_by} at ${when(loaded.valid_from)}.`
})

const newestFirst = computed(() => (versions.value ?? []).map((version, index) => ({ version, number: index + 1 })).reverse())

const comparison = computed(() => {
  const [from, to] = [...compared.value].sort((a, b) => a - b)
  if (from === undefined || to === undefined || !versions.value) return null
  const before = versions.value[from - 1]
  const after = versions.value[to - 1]
  if (!before || !after) return null
  return { from, to, lines: lineDiff(before.text, after.text) }
})

function toggleCompared(number: number) {
  if (compared.value.includes(number)) {
    compared.value = compared.value.filter((picked) => picked !== number)
    return
  }
  compared.value = [...compared.value, number].slice(-2)
}

function messageOf(error: unknown): string {
  return error instanceof Error ? error.message : String(error)
}

// A failed read keeps `versions` null and says why, so no failure reads as a document with no history.
async function readVersions(document: DocumentName) {
  try {
    const read = await documentVersions(document)
    if (document === name.value) {
      versions.value = read
      versionsRefusal.value = ''
    }
  } catch (error) {
    if (document === name.value) versionsRefusal.value = messageOf(error)
  }
}

async function open(document: DocumentName) {
  notice.value = null
  loadRefusal.value = ''
  stored.value = null
  compared.value = []
  versions.value = null
  versionsRefusal.value = ''
  try {
    if (!drafts[document]) {
      const loaded = await loadDocument(document)
      drafts[document] = { loaded, text: loaded.text }
    }
  } catch (error) {
    if (document === name.value) loadRefusal.value = messageOf(error)
    return
  }
  await readVersions(document)
}

watch(name, open, { immediate: true })

onMounted(async () => {
  try {
    listed.value = await listDocuments()
  } catch (error) {
    listRefusal.value = messageOf(error)
  }
})

async function save() {
  const document = name.value
  const editing = drafts[document]
  if (!editing || saving.value) return
  saving.value = true
  notice.value = null
  try {
    const saved = await saveDocument(document, editing.text, editing.loaded.version)
    // Another save may land between the two requests, and the edit stands on the version this one wrote.
    const held = await loadDocument(document)
    editing.loaded = held.version === saved.version ? held : { text: editing.text, version: saved.version }
    stored.value = null
    notice.value = saved.changed
      ? { kind: 'saved', text: `${document} now stands at version ${saved.version}.` }
      : { kind: 'note', text: `${document} already held this text, so nothing was written.` }
    await readVersions(document)
  } catch (error) {
    notice.value = { kind: 'refusal', text: messageOf(error) }
    if (error instanceof Refused && error.status === 409) await showStored(document)
  } finally {
    saving.value = false
  }
}

async function showStored(document: DocumentName) {
  try {
    const held = await loadDocument(document)
    if (document === name.value) stored.value = held
    await readVersions(document)
  } catch (error) {
    notice.value = { kind: 'refusal', text: messageOf(error) }
  }
}

function startFromStored() {
  const editing = draft.value
  if (!editing || !stored.value) return
  editing.loaded = stored.value
  editing.text = stored.value.text
  stored.value = null
  notice.value = null
}

function keepEditOnStored() {
  const editing = draft.value
  if (!editing || !stored.value) return
  editing.loaded = stored.value
  stored.value = null
  notice.value = { kind: 'note', text: 'Your edit now names the stored version, so a save replaces the stored text with it.' }
}

function saveOnShortcut(event: KeyboardEvent) {
  if (event.key === 's' && (event.ctrlKey || event.metaKey)) {
    event.preventDefault()
    if (unsaved.value) void save()
  }
}
</script>

<style scoped>
.documents {
  display: grid;
  gap: var(--space-4);
}

.documents__body {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 22rem;
  gap: var(--space-5);
  align-items: start;
}

@media (max-width: 60rem) {
  .documents__body {
    grid-template-columns: minmax(0, 1fr);
  }
}

.documents__editor {
  display: grid;
  gap: var(--space-3);
}

.documents__loaded,
.documents__loading,
.documents__hint {
  margin: 0;
  color: var(--ink-muted);
  font-size: var(--size-small);
}

.documents__text {
  width: 100%;
  min-height: 62vh;
  resize: vertical;
  padding: var(--space-4);
  font-family: var(--font-mono);
  font-size: var(--size-small);
  line-height: 1.6;
  color: var(--ink);
  background: var(--paper-raised);
  border: 1px solid var(--rule);
  border-radius: var(--radius);
  box-shadow: var(--shadow);
  tab-size: 2;
}

.documents__actions {
  display: flex;
  gap: var(--space-3);
  align-items: center;
  flex-wrap: wrap;
}

.documents__stored {
  display: grid;
  gap: var(--space-3);
  padding: var(--space-4);
  border: 1px solid var(--refusal);
  border-radius: var(--radius);
}

.documents__stored h2 {
  font-size: 1rem;
}

.documents__stored p {
  margin: 0;
  font-size: var(--size-small);
}

.documents__versions {
  display: grid;
  gap: var(--space-3);
  padding: var(--space-4);
  background: var(--paper-raised);
  border: 1px solid var(--rule);
  border-radius: var(--radius);
}

.documents__versions h2,
.documents__versions h3 {
  font-size: 1rem;
}

.documents__version-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  gap: var(--space-1);
  max-height: 22rem;
  overflow-y: auto;
}

.documents__version {
  display: grid;
  grid-template-columns: 3rem 1fr auto;
  column-gap: var(--space-2);
  font-size: var(--size-small);
  padding: var(--space-1) 0;
  border-bottom: 1px solid var(--rule);
}

.documents__version-number {
  font-family: var(--font-mono);
  font-weight: 700;
}

.documents__version-by {
  grid-column: 2;
  color: var(--ink-muted);
}

.documents__version-compare {
  grid-column: 3;
  grid-row: 1 / span 2;
  align-self: center;
  display: flex;
  gap: var(--space-1);
  align-items: center;
  color: var(--ink-muted);
}
</style>
