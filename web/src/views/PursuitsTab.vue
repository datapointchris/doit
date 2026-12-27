<template>
  <section class="pursuits">
    <TabLinks
      :links="kindLinks"
      label="what the pursuits register holds" />
    <TabLinks
      :links="recordLinks"
      :label="kind" />
    <NoticeLine
      v-if="listRefusal"
      kind="refusal">
      {{ listRefusal }}
    </NoticeLine>

    <div class="pursuits__body">
      <div
        v-if="edit"
        class="pursuits__editor">
        <header class="pursuits__header">
          <h2
            v-if="edit.loaded"
            class="pursuits__name"
            data-testid="record-name-heading">
            {{ edit.name }}
          </h2>
          <h2
            v-else
            class="pursuits__name">
            add a {{ KIND_WORDS[kind] }}
          </h2>
          <a
            v-if="edit.loaded"
            href="#saved-versions"
            class="pursuits__versions-link">
            saved versions ›
          </a>
        </header>
        <p
          v-if="kind === 'pursuits' && edit.loaded && covering"
          class="pursuits__covered"
          data-testid="record-covered">
          <RouterLink :to="`/goals/${encodeURIComponent(covering.goal)}`">Goal {{ covering.goal }}</RouterLink>
          paces this pursuit and asks {{ covering.asks }} of it. While the goal covers it, its period asks in place of the pace below.
        </p>
        <p
          v-if="edit.loaded"
          class="pursuits__loaded"
          data-testid="record-loaded">
          Loaded the version set by {{ edit.loaded.edited_by ?? 'nobody' }} at {{ when(edit.loaded.valid_from) }}.
        </p>
        <div
          v-else
          class="pursuits__new-name">
          <label
            for="record-new-name"
            class="pursuits__new-name-label">
            name
          </label>
          <input
            id="record-new-name"
            v-model="edit.name"
            class="pursuits__new-name-input"
            data-testid="field-name"
            autocomplete="off" />
          <p class="pursuits__hint">{{ FIELD_HELP[kind].name }}</p>
        </div>

        <RecordForm
          :key="kind"
          v-model="edit.form"
          :kind="kind" />

        <div class="pursuits__actions">
          <ActionButton
            kind="primary"
            data-testid="record-save"
            :disabled="!unsaved"
            :busy="saving"
            @click="save">
            save
          </ActionButton>
          <ActionButton
            v-if="edit.loaded && !confirmingRemove"
            data-testid="record-remove"
            :disabled="saving"
            @click="confirmingRemove = true">
            remove
          </ActionButton>
          <NoticeLine
            v-if="notice"
            :kind="notice.kind">
            {{ notice.text }}
          </NoticeLine>
        </div>

        <div
          v-if="confirmingRemove && edit.loaded"
          class="pursuits__confirm"
          data-testid="record-remove-confirm">
          <p>Remove {{ edit.name }}? Its saved versions keep it{{ kind === 'pursuits' ? ', and its journal stays' : '' }}.</p>
          <div class="pursuits__actions">
            <ActionButton
              data-testid="record-remove-yes"
              :busy="removing"
              @click="remove">
              remove {{ edit.name }}
            </ActionButton>
            <ActionButton @click="confirmingRemove = false">keep it</ActionButton>
          </div>
        </div>

        <div
          v-if="stored"
          class="pursuits__stored"
          data-testid="record-stored">
          <h3>The stored {{ KIND_WORDS[kind] }}, set by {{ stored.edited_by ?? 'nobody' }} at {{ when(stored.valid_from) }}</h3>
          <p>What a save of your edit would change in it:</p>
          <TextDiff
            :lines="storedDiff"
            :label="`the stored ${KIND_WORDS[kind]} against your edit`" />
          <div class="pursuits__actions">
            <ActionButton
              data-testid="record-take-stored"
              @click="startFromStored">
              start from the stored {{ KIND_WORDS[kind] }}
            </ActionButton>
            <ActionButton
              data-testid="record-keep-edit"
              @click="keepEditOnStored">
              keep my edit on the stored version
            </ActionButton>
          </div>
        </div>
      </div>
      <NoticeLine
        v-else-if="loadRefusal"
        kind="refusal">
        {{ loadRefusal }}
      </NoticeLine>
      <p
        v-else
        class="pursuits__hint">
        Reading the {{ kind }}…
      </p>

      <SavedVersions
        v-if="name"
        id="saved-versions"
        :key="`${kind}/${name}`"
        :versions="versions"
        :refusal="versionsRefusal"
        title="saved versions" />
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { RECORD_KINDS, createRecord, deleteRecord, listRecords, recordVersions, setRecord } from '../api/records'
import type { Covered, RecordKind, RecordList, StoredRecord } from '../api/records'
import { Refused } from '../api/request'
import ActionButton from '../components/ActionButton.vue'
import { lineDiff } from '../components/line-diff'
import NoticeLine from '../components/NoticeLine.vue'
import RecordForm from '../components/RecordForm.vue'
import type { SavedVersion } from '../components/saved-version'
import SavedVersions from '../components/SavedVersions.vue'
import TabLinks from '../components/TabLinks.vue'
import TextDiff from '../components/TextDiff.vue'
import { when } from '../components/when'
import { editKey, edits, isUnsavedEdit } from '../records/edits'
import { FIELD_HELP } from '../records/field-help'
import { emptyForm, formOf, inKeyOrderOf, settingsOf, yamlOf } from '../records/forms'

const props = defineProps<{ kind: RecordKind; name: string | null }>()
const router = useRouter()

const KIND_WORDS: Record<RecordKind, string> = { pursuits: 'pursuit', piles: 'pile', cycles: 'cycle' }

type Notice = { kind: 'refusal' | 'saved' | 'note'; text: string }

const listed = ref<StoredRecord[]>([])
// Each pursuit a goal covers, by name, as the pursuits read answers it.
const covered = ref<Record<string, Covered>>({})
const listRefusal = ref('')
const loadRefusal = ref('')
const notice = ref<Notice | null>(null)
// A notice a save or a removal leaves for the record the page moves to.
let noticeAfterMove: Notice | null = null
const saving = ref(false)
const removing = ref(false)
const confirmingRemove = ref(false)
// The record the service holds, read after a write it refused as stale.
const stored = ref<StoredRecord | null>(null)
// Null until a read of the current record's versions answers.
const versions = ref<SavedVersion[] | null>(null)
const versionsRefusal = ref('')

const edit = computed(() => edits[editKey(props.kind, props.name)])
const covering = computed(() => (props.name === null ? null : (covered.value[props.name] ?? null)))
const unsaved = computed(() => isUnsavedEdit(props.kind, props.name))

const kindLinks = computed(() =>
  RECORD_KINDS.map((kind) => ({ to: `/${kind}`, label: kind, current: kind === props.kind, testid: `kind-tab-${kind}` })),
)

const recordLinks = computed(() => [
  ...listed.value.map((record) => ({
    to: `/${props.kind}/${encodeURIComponent(record.name)}`,
    label: isUnsavedEdit(props.kind, record.name) ? `${record.name} •` : record.name,
    current: record.name === props.name,
    testid: `record-link-${record.name}`,
  })),
  {
    to: `/${props.kind}`,
    label: isUnsavedEdit(props.kind, null) ? `+ add a ${KIND_WORDS[props.kind]} •` : `+ add a ${KIND_WORDS[props.kind]}`,
    current: props.name === null,
    testid: 'record-add',
  },
])

const storedDiff = computed(() => {
  if (!stored.value || !edit.value) return []
  const held = yamlOf(stored.value.settings)
  const built = settingsOf(props.kind, edit.value.form)
  return lineDiff(held, 'settings' in built ? yamlOf(inKeyOrderOf(built.settings, stored.value.settings)) : held)
})

function messageOf(error: unknown): string {
  return error instanceof Error ? error.message : String(error)
}

function isCurrent(kind: RecordKind, name: string | null): boolean {
  return kind === props.kind && name === props.name
}

// How a write on one record ended. Where the person has moved to another
// record since, the notice names the record it is about.
function report(kind: RecordKind, name: string | null, ended: Notice) {
  if (isCurrent(kind, name)) notice.value = ended
  else notice.value = { ...ended, text: `${name ?? `The new ${KIND_WORDS[kind]}`}: ${ended.text}` }
}

async function readList(kind: RecordKind): Promise<RecordList | null> {
  try {
    const read = await listRecords(kind)
    if (kind === props.kind) {
      listed.value = read.records
      covered.value = read.covered
      listRefusal.value = ''
    }
    return read
  } catch (error) {
    if (kind === props.kind) listRefusal.value = messageOf(error)
    return null
  }
}

// A failed read keeps `versions` null and says why, so no failure reads as a record with no history.
async function readVersions(kind: RecordKind, name: string) {
  try {
    const read = await recordVersions(kind, name)
    if (!isCurrent(kind, name)) return
    versions.value = read.map((version) => ({
      text: yamlOf(version.settings),
      edited_by: version.edited_by,
      valid_from: version.valid_from,
    }))
    versionsRefusal.value = ''
  } catch (error) {
    if (isCurrent(kind, name)) versionsRefusal.value = messageOf(error)
  }
}

async function open([kind, name]: [RecordKind, string | null], before?: [RecordKind, string | null]) {
  // Another kind's names never stand under this kind's links while its read is out.
  if (before && before[0] !== kind) {
    listed.value = []
    covered.value = {}
  }
  notice.value = noticeAfterMove
  noticeAfterMove = null
  loadRefusal.value = ''
  stored.value = null
  confirmingRemove.value = false
  versions.value = null
  versionsRefusal.value = ''
  const key = editKey(kind, name)
  if (name === null) edits[key] ??= { kind, loaded: null, name: '', form: emptyForm(kind) }
  const read = await readList(kind)
  if (name === null || !isCurrent(kind, name)) return
  // An edit holding input stays as typed, and a stale save of it is refused.
  // Any other edit starts again from what the service holds now.
  const held = edits[key]
  if (!held || !isUnsavedEdit(kind, name)) {
    if (read === null && !held) {
      loadRefusal.value = `${name} could not be opened, because the ${kind} could not be read.`
      versionsRefusal.value = listRefusal.value
      return
    }
    if (read !== null) {
      const record = read.records.find((found) => found.name === name)
      if (!record) {
        delete edits[key]
        loadRefusal.value = `The service holds no ${KIND_WORDS[kind]} named ${name}.`
        return
      }
      edits[key] = { kind, loaded: record, name, form: formOf(kind, record.settings) }
    }
  }
  await readVersions(kind, name)
}

watch(() => [props.kind, props.name] as [RecordKind, string | null], open, { immediate: true })

async function save() {
  const kind = props.kind
  const editing = edit.value
  if (!editing || saving.value) return
  const built = settingsOf(kind, editing.form)
  if ('refusal' in built) {
    notice.value = { kind: 'refusal', text: built.refusal }
    return
  }
  // The record this save is for, null while it is a record to create.
  const savedName = editing.loaded ? editing.name : null
  saving.value = true
  notice.value = null
  try {
    if (!editing.loaded) {
      const name = editing.name.trim()
      const written = await createRecord(kind, name, built.settings)
      edits[editKey(kind, name)] = { kind, loaded: written.record, name, form: formOf(kind, written.record.settings) }
      noticeAfterMove = written.changed
        ? { kind: 'saved', text: `${name} is added.` }
        : { kind: 'note', text: `${name} already held these settings, so nothing was written.` }
      // The new record's edit goes once the page has moved off it, so the form never unmounts between them.
      await router.push(`/${kind}/${encodeURIComponent(name)}`)
      delete edits[editKey(kind, null)]
      return
    }
    const name = editing.name
    const written = await setRecord(kind, name, built.settings, editing.loaded.version)
    editing.loaded = written.record
    editing.form = formOf(kind, written.record.settings)
    if (isCurrent(kind, name)) stored.value = null
    report(
      kind,
      name,
      written.changed
        ? { kind: 'saved', text: `${name} now stands at version ${written.record.version}.` }
        : { kind: 'note', text: `${name} already held these settings, so nothing was written.` },
    )
    await Promise.all([readList(kind), readVersions(kind, name)])
  } catch (error) {
    report(kind, savedName, { kind: 'refusal', text: messageOf(error) })
    if (error instanceof Refused && error.status === 409 && editing.loaded) await showStored(kind, editing.name)
  } finally {
    saving.value = false
  }
}

async function remove() {
  const kind = props.kind
  const editing = edit.value
  if (!editing?.loaded || removing.value) return
  const name = editing.name
  removing.value = true
  try {
    await deleteRecord(kind, name, editing.loaded.version)
    delete edits[editKey(kind, name)]
    noticeAfterMove = { kind: 'saved', text: `${name} is removed. Its saved versions keep it.` }
    await router.push(`/${kind}`)
  } catch (error) {
    if (isCurrent(kind, name)) confirmingRemove.value = false
    report(kind, name, { kind: 'refusal', text: messageOf(error) })
    if (error instanceof Refused && error.status === 409) await showStored(kind, name)
  } finally {
    removing.value = false
  }
}

async function showStored(kind: RecordKind, name: string) {
  const read = await readList(kind)
  if (!isCurrent(kind, name) || read === null) return
  stored.value = read.records.find((held) => held.name === name) ?? null
  if (!stored.value) notice.value = { kind: 'refusal', text: `${name} was removed since this edit loaded it, so nothing holds it to set.` }
  await readVersions(kind, name)
}

function startFromStored() {
  const editing = edit.value
  if (!editing || !stored.value) return
  editing.loaded = stored.value
  editing.form = formOf(props.kind, stored.value.settings)
  stored.value = null
  notice.value = null
}

function keepEditOnStored() {
  const editing = edit.value
  if (!editing || !stored.value) return
  editing.loaded = stored.value
  stored.value = null
  notice.value = {
    kind: 'note',
    text: `Your edit now names the stored version, so a save replaces the stored ${KIND_WORDS[props.kind]} with it.`,
  }
}
</script>

<style scoped>
.pursuits {
  display: grid;
  gap: var(--space-4);
}

.pursuits__body {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 22rem;
  gap: var(--space-5);
  align-items: start;
}

@media (max-width: 60rem) {
  .pursuits__body {
    grid-template-columns: minmax(0, 1fr);
  }
}

.pursuits__editor {
  display: grid;
  gap: var(--space-4);
  padding: var(--space-4) var(--space-5);
  background: var(--paper-raised);
  border: 1px solid var(--rule);
  border-radius: var(--radius);
}

.pursuits__header {
  display: flex;
  align-items: baseline;
  gap: var(--space-4);
}

.pursuits__name {
  font-family: var(--font-mono);
  font-size: 1.125rem;
}

.pursuits__versions-link {
  margin-left: auto;
  font-size: var(--size-small);
  color: var(--ink-muted);
}

.pursuits__covered {
  margin: 0;
  padding: var(--space-2) var(--space-3);
  background: var(--accent-wash);
  border-radius: var(--radius);
  font-size: var(--size-small);
}

.pursuits__loaded,
.pursuits__hint {
  margin: 0;
  color: var(--ink-muted);
  font-size: var(--size-small);
}

.pursuits__new-name {
  display: grid;
  grid-template-columns: 7rem minmax(0, 1fr) minmax(0, 18rem);
  gap: var(--space-4);
  align-items: baseline;
}

.pursuits__new-name-label {
  font-family: var(--font-mono);
  font-size: var(--size-small);
  color: var(--ink-muted);
}

.pursuits__new-name-input {
  font: inherit;
  font-family: var(--font-mono);
  font-size: var(--size-small);
  padding: var(--space-2) var(--space-3);
  color: var(--ink);
  background: var(--paper-raised);
  border: 1px solid var(--rule);
  border-radius: var(--radius);
}

.pursuits__actions {
  display: flex;
  gap: var(--space-3);
  align-items: center;
  flex-wrap: wrap;
}

.pursuits__confirm,
.pursuits__stored {
  display: grid;
  gap: var(--space-3);
  padding: var(--space-4);
  border: 1px solid var(--refusal);
  border-radius: var(--radius);
}

.pursuits__confirm p,
.pursuits__stored p {
  margin: 0;
  font-size: var(--size-small);
}

.pursuits__stored h3 {
  font-size: 1rem;
}
</style>
