<template>
  <div class="simulation">

    <h2>Simulation</h2>

    <div class="row">
      <button
        class="action primary"
        :disabled="!canStart"
        @click="traffic.command('start')"
      >
        {{ traffic.mode === 'paused' ? 'Resume' : 'Start' }}
      </button>
      <button
        class="action"
        :disabled="traffic.mode !== 'running' || traffic.busy"
        @click="traffic.command('pause')"
      >
        Pause
      </button>
      <button
        class="action"
        :disabled="!ready || traffic.busy"
        @click="traffic.command('reset')"
      >
        Reset
      </button>
    </div>

    <div class="row rate">
      <span class="label">Pace</span>
      <span class="segmented">
        <button
          v-for="pace in PACES"
          :key="pace.rate"
          :class="{ on: traffic.rate === pace.rate }"
          :title="pace.rate === MAX_RATE ? 'As fast as this machine simulates' : ''"
          @click="traffic.setRate(pace.rate)"
        >
          {{ pace.label }}
        </button>
      </span>
    </div>

    <p v-if="!ready" class="notice">{{ notice }}</p>
    <p v-if="traffic.error" class="notice bad">{{ traffic.error }}</p>

    <dl class="state">
      <dt>Rate reached</dt>
      <dd>{{ rateReached }}</dd>
      <dt>Corridors</dt>
      <dd>{{ traffic.corridors }}</dd>
      <dt>Aircraft flying</dt>
      <dd>{{ traffic.run.aircraft?.active ?? 0 }}</dd>
      <dt>Released</dt>
      <dd>{{ packages.released }}</dd>
      <dt>Waiting</dt>
      <dd>{{ packages.waiting }}</dd>
      <dt>In flight</dt>
      <dd>{{ packages.in_flight }}</dd>
      <dt>Delivered</dt>
      <dd>{{ packages.delivered }}</dd>
      <dt>Lost</dt>
      <dd>{{ packages.lost }}</dd>
      <dt>Aircraft lost · contacts</dt>
      <dd>{{ traffic.run.aircraft?.lost.length ?? 0 }} · {{ traffic.run.collisions ?? 0 }}</dd>
    </dl>

    <div class="balance" :class="{ broken: !balanced }">
      {{ packages.released }} = {{ packages.waiting }} + {{ packages.in_flight }}
      + {{ packages.delivered }} + {{ packages.lost }}
      <span>(released = waiting + in flight + delivered + lost)</span>
    </div>

    <div class="legend">
      <span><i class="loaded" />Aircraft with a package</span>
      <span><i class="returning" />Aircraft returning empty</span>
      <span><b>2/4 · 3</b>At a droneport: aircraft ready / based there · packages waiting</span>
    </div>

  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'

import { MAX_RATE, PACES, useTrafficStore } from '@/core/state/trafficStore'

const traffic = useTrafficStore()

const ready = computed(() => traffic.loom === 'ready')

const canStart = computed(
  () => ready.value && traffic.mode !== 'running' && !traffic.busy,
)

const packages = computed(
  () =>
    traffic.run.packages ?? {
      released: 0,
      waiting: 0,
      in_flight: 0,
      delivered: 0,
      lost: 0,
    },
)

const balanced = computed(() => {
  const p = packages.value
  return p.released === p.waiting + p.in_flight + p.delivered + p.lost
})

const rateReached = computed(() => {
  if (traffic.mode !== 'running') {
    return '–'
  }
  const reached = traffic.run.rate_reached ?? 0
  const asked = traffic.run.rate_asked ?? traffic.rate
  if (asked >= MAX_RATE) {
    return `${reached.toFixed(1)}× (machine limit)`
  }
  return `${reached.toFixed(1)}× of ${asked}× asked`
})

const notice = computed(() => {
  if (traffic.loom === 'off') {
    return 'Loom is off: no address of its service is configured.'
  }
  if (traffic.loom === 'unreachable') {
    return `Loom is not reachable. ${traffic.detail}`
  }
  if (traffic.loom === 'refused') {
    return `Loom refused the network. ${traffic.detail}`
  }
  return ''
})
</script>

<style scoped>
.simulation {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.label {
  color: var(--text-secondary);
}

.action {
  border: 1px solid rgba(255, 255, 255, 0.12);
  background: rgba(255, 255, 255, 0.07);
  color: var(--text-primary);
  padding: 8px 14px;
  border-radius: 12px;
  font-weight: 600;
  cursor: pointer;
}

.action:hover:not(:disabled) {
  background: rgba(255, 255, 255, 0.13);
}

.action.primary {
  background: rgba(73, 198, 255, 0.2);
  border-color: rgba(73, 198, 255, 0.5);
}

.action:disabled {
  opacity: 0.4;
  cursor: default;
}

.segmented {
  display: inline-flex;
  border: 1px solid rgba(255, 255, 255, 0.12);
  border-radius: 12px;
  overflow: hidden;
}

.segmented button {
  border: 0;
  background: transparent;
  color: var(--text-secondary);
  padding: 7px 9px;
  cursor: pointer;
  font-weight: 600;
  white-space: nowrap;
  font-size: 13px;
}

.segmented button.on {
  background: rgba(73, 198, 255, 0.22);
  color: var(--text-primary);
}

.notice {
  margin: 0;
  font-size: 12.5px;
  line-height: 1.4;
  color: var(--text-secondary);
  overflow-wrap: anywhere;
}

.notice.bad {
  color: var(--danger);
}

.state {
  display: grid;
  grid-template-columns: 1fr auto;
  gap: 5px 12px;
  margin: 0;
  font-variant-numeric: tabular-nums;
}

.state dt {
  color: var(--text-secondary);
}

.state dd {
  margin: 0;
  font-weight: 600;
  text-align: right;
}

.balance {
  font-size: 12px;
  color: var(--accent-2);
  font-variant-numeric: tabular-nums;
}

.balance.broken {
  color: var(--danger);
}

.balance span {
  display: block;
  color: var(--text-muted);
}

.legend {
  display: flex;
  flex-direction: column;
  gap: 6px;
  font-size: 12.5px;
  color: var(--text-secondary);
}

.legend i {
  display: inline-block;
  width: 12px;
  height: 12px;
  border-radius: 50%;
  margin-right: 8px;
  vertical-align: -1px;
}

.legend i.loaded {
  background: #fde68a;
  box-shadow: 0 0 6px #fde68a;
}

.legend b {
  margin-right: 8px;
  color: var(--text-primary);
  font-weight: 600;
}

.legend i.returning {
  border: 2px solid #93c5fd;
}
</style>
