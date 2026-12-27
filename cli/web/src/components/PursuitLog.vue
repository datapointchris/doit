<template>
  <template v-if="logKey">
    <template v-if="timed">
      <PickButton
        v-for="amount in amounts"
        :key="amount"
        kind="chip amount"
        :class="{ default: amount === startsAt }"
        :pick-key="logKey"
        :pick="pickAt(amount)"
        :hint="amount === startsAt ? 'Enter in what was it? logs this amount' : undefined"
        @pick="emit('log', logKey, amount)">
        {{ minutesText(amount) }}
      </PickButton>
    </template>
    <PickButton
      v-else
      kind="chip go"
      :pick-key="logKey"
      :pick="pickOf(picks, logKey)"
      @pick="emit('log', logKey, null)">
      <template #default="{ look }">{{ look === 'done' ? 'done ✓' : 'done' }}</template>
    </PickButton>
  </template>
  <PickButton
    v-for="choice in keyed"
    :key="choice.id ?? choice.title"
    kind="chip"
    :pick-key="choice.key"
    :pick="pickOf(picks, choice.key)"
    :hint="choiceText(choice)"
    @pick="choice.key && emit('log', choice.key, timed ? startsAt : null)">
    {{ choice.title }}
  </PickButton>
  <span
    v-for="choice in shown"
    :key="choice.id ?? choice.title"
    class="shown-choice"
    :title="choiceText(choice)">
    {{ choice.title }}
    <span
      v-if="choice.by"
      class="by">
      · {{ choice.by }}
    </span>
  </span>
  <span
    v-if="choicesError"
    class="failed">
    {{ choicesError }}
  </span>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { amountsFor, minutesText, pickOf, startingAmount, type Choice, type ShownPick, type Unit } from '../panel'
import PickButton from './PickButton.vue'

const props = defineProps<{
  unit: Unit | 'rows'
  usualMinutes: number | null
  /** What the pursuit's own log picks. Null on one that writes through, whose log is a choice's. */
  logKey: string | null
  choices: Choice[]
  choicesError: string | null
  picks: ShownPick[]
}>()
const emit = defineEmits<{ log: [key: string, minutes: number | null] }>()

const timed = computed(() => props.unit === 'minutes')
const amounts = computed(() => amountsFor(props.usualMinutes))
const startsAt = computed(() => startingAmount(props.usualMinutes))
// A choice with a key is one a log completes, such as a task. One without is only shown, such as a book on the shelf.
const keyed = computed(() => props.choices.filter((choice) => choice.key !== null))
const shown = computed(() => props.choices.filter((choice) => choice.key === null))

const choiceText = (choice: Choice) => (choice.by ? `${choice.title} · ${choice.by}` : choice.title)

// The amounts share the pursuit's key, so its pick shows on the amount it logs.
function pickAt(amount: number): ShownPick | null {
  const pick = pickOf(props.picks, props.logKey)
  return pick && pick.minutes === amount ? pick : null
}
</script>
