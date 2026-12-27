<template>
  <div
    class="period-review"
    :data-testid="`period-review-${period.goal}`">
    <p class="period-review__line">
      <RouterLink :to="`/goals/${encodeURIComponent(period.goal)}`">{{ period.goal }}</RouterLink>
      · {{ period.span_text }} ·
      <template v-if="period.error">failed to read: {{ period.error }}</template>
      <template v-else>{{ period.done_text }}</template>
    </p>
    <p
      v-if="period.choices_text"
      class="period-review__choices">
      {{ period.choices_text }}
    </p>
    <div class="period-review__answers">
      <ActionButton
        data-testid="period-renew"
        :busy="busy === 'renew'"
        :disabled="busy !== null"
        @click="send({ answer: 'renew' })">
        renew
      </ActionButton>
      <ActionButton
        v-if="period.proposed_amount !== null"
        data-testid="period-recalculate"
        :busy="busy === 'recalculate'"
        :disabled="busy !== null"
        @click="send({ answer: 'recalculate' })">
        recalculate
      </ActionButton>
      <span class="period-review__change">
        <ActionButton
          data-testid="period-change"
          :busy="busy === 'change'"
          :disabled="busy !== null"
          @click="change">
          change the amount to
        </ActionButton>
        <input
          v-model="amount"
          class="period-review__input"
          inputmode="decimal"
          :aria-label="`the amount each period asks, in ${period.unit}`"
          data-testid="period-amount"
          autocomplete="off" />
        <span class="period-review__unit">{{ period.unit }}</span>
      </span>
      <ActionButton
        data-testid="period-end"
        :busy="busy === 'end'"
        :disabled="busy !== null"
        @click="send({ answer: 'end' })">
        end the goal
      </ActionButton>
    </div>
    <label class="period-review__note">
      note
      <input
        v-model="note"
        class="period-review__input period-review__input--note"
        data-testid="period-note"
        autocomplete="off" />
    </label>
    <NoticeLine
      v-if="refusal"
      kind="refusal">
      {{ refusal }}
    </NoticeLine>
  </div>
</template>

<script setup lang="ts">
// One closed period that waits for review, and the four answers `doit goals
// periods` takes, sent to the same route. The service says what each sets.
// An answer refused as stale asks the tab to read the period again.
import { ref } from 'vue'
import { answerPeriod, type Period, type PeriodAnswer, type PeriodAnswerKind } from '../api/goals'
import { Refused } from '../api/request'
import ActionButton from './ActionButton.vue'
import NoticeLine from './NoticeLine.vue'

const props = defineProps<{ period: Period; version: string }>()
const emit = defineEmits<{ answered: [answer: PeriodAnswerKind]; stale: [refusal: string] }>()

const amount = ref('')
const note = ref('')
const busy = ref<PeriodAnswerKind | null>(null)
const refusal = ref('')

function change() {
  const typed = Number(amount.value)
  if (!amount.value.trim() || !Number.isFinite(typed)) {
    refusal.value = `change sets the amount each period asks, in ${props.period.unit}, so it needs a number.`
    return
  }
  void send({ answer: 'change', amount: typed })
}

async function send(answer: PeriodAnswer) {
  busy.value = answer.answer
  refusal.value = ''
  try {
    await answerPeriod(
      props.period.goal,
      props.period.starts_on,
      note.value.trim() ? { ...answer, note: note.value.trim() } : answer,
      props.version,
    )
    emit('answered', answer.answer)
  } catch (error) {
    refusal.value = error instanceof Error ? error.message : String(error)
    if (error instanceof Refused && error.status === 409) emit('stale', refusal.value)
  } finally {
    busy.value = null
  }
}
</script>

<style scoped>
.period-review {
  display: grid;
  gap: var(--space-2);
  padding: var(--space-3) var(--space-4);
  border: 1px solid var(--rule);
  border-radius: var(--radius);
  background: var(--paper-raised);
}

.period-review p {
  margin: 0;
  font-size: var(--size-small);
}

.period-review__line {
  font-family: var(--font-mono);
}

.period-review__choices,
.period-review__unit {
  color: var(--ink-muted);
}

.period-review__answers {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2) var(--space-3);
  align-items: center;
}

.period-review__change {
  display: inline-flex;
  gap: var(--space-2);
  align-items: center;
  font-size: var(--size-small);
}

.period-review__note {
  display: flex;
  gap: var(--space-2);
  align-items: center;
  font-size: var(--size-small);
  color: var(--ink-muted);
}

.period-review__input {
  width: 6rem;
  font: inherit;
  font-family: var(--font-mono);
  font-size: var(--size-small);
  padding: var(--space-1) var(--space-2);
  color: var(--ink);
  background: var(--paper-raised);
  border: 1px solid var(--rule);
  border-radius: var(--radius);
}

.period-review__input--note {
  flex: 1;
  width: auto;
}
</style>
