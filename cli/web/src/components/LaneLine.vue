<template>
  <PanelLine
    :name="lane.name"
    :data-lane="lane.name">
    <span
      v-if="lane.reason"
      class="failed">
      {{ lane.reason }}
    </span>
    <span
      v-else-if="lane.status === 'unavailable'"
      class="failed">
      {{ lane.name }} could not be read
    </span>
    <template
      v-for="{ row, gone } in rows"
      :key="identity(row)">
      <PickButton
        v-if="row.key"
        kind="chip"
        :pick-key="row.key"
        :pick="pickOf(picks, row.key)"
        :done="gone"
        :hint="hintOf(row)"
        @pick="row.key && store.click(row.key)">
        {{ row.label || row.text }}
      </PickButton>
      <span
        v-else
        class="lane-text"
        :title="row.handle || undefined">
        {{ row.text || row.label }}
        <span
          v-if="row.note"
          class="note"
          :class="{ late: row.urgency === 'overdue' }">
          {{ row.note }}
        </span>
      </span>
    </template>
    <span
      v-if="lane.total > lane.rows.length"
      class="not-listed">
      {{ lane.total - lane.rows.length }} more not listed here
    </span>
  </PanelLine>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { pickOf, type Lane, type LaneRow, type ShownPick } from '../panel'
import { usePanelStore } from '../store'
import PanelLine from './PanelLine.vue'
import PickButton from './PickButton.vue'

const props = defineProps<{ lane: Lane; picks: ShownPick[] }>()
const store = usePanelStore()

const identity = (row: LaneRow) => row.key ?? (row.label || row.text)
// A row done on this page keeps its place, drawn done, after the view drops it.
const rows = computed(() => store.steady(`lane:${props.lane.name}`, props.lane.rows, identity, (row) => [row.key]))
// A chip names its row, so what it does, how late it is and the command that does it sit in its title.
const hintOf = (row: LaneRow) => [row.text, row.note, row.handle].filter(Boolean).join(' · ')
</script>
