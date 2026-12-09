<template>

  <div>

    <h2>Inspector</h2>

    <div v-if="droneport" class="inspected">
      <strong>Droneport {{ droneport.name }}</strong>
      <span>Position: {{ droneport.lat.toFixed(5) }}, {{ droneport.lon.toFixed(5) }}</span>
      <template v-if="count">
        <span>Aircraft ready: {{ count.ready }} of {{ count.fleet }} based here</span>
        <span>Aircraft away or assigned: {{ count.fleet - count.ready }}</span>
        <span>Packages waiting: {{ count.waiting }}</span>
      </template>
      <span v-else>Not in the network of the run: no corridor reaches it.</span>
    </div>
    <div v-else-if="aircraft" class="inspected">
      <strong>Aircraft {{ aircraft.id }}</strong>
      <span>State: {{ aircraft.state === 'loaded' ? 'with a package' : 'returning empty' }}</span>
      <span>Corridor: droneport {{ corridor.from }} to {{ corridor.to }}</span>
      <span>Position: {{ aircraft.lat.toFixed(5) }}, {{ aircraft.lon.toFixed(5) }}</span>
    </div>
    <p v-else-if="traffic.selected">Aircraft {{ traffic.selected }}: on the ground.</p>
    <p v-else>No selection. Click an aircraft or a droneport.</p>

  </div>

</template>

<script setup lang="ts">
import { computed } from 'vue'

import { useTrafficStore } from '@/core/state/trafficStore'

const traffic = useTrafficStore()

const aircraft = computed(() => traffic.selectedAircraft)

const droneport = computed(() => traffic.selectedDroneport)

const count = computed(() =>
  droneport.value ? traffic.run.droneports?.[droneport.value.name] : undefined,
)

// An identifier is "origin>destination#n": the n-th aircraft based at the
// origin that flies the corridor to the destination.
const corridor = computed(() => {
  const [legs] = (traffic.selected ?? '').split('#')
  const [from, to] = legs.split('>')
  return { from, to }
})
</script>

<style scoped>
.inspected {
  display: flex;
  flex-direction: column;
  gap: 4px;
  color: var(--text-secondary);
}

.inspected strong {
  color: var(--text-primary);
}

p {
  color: var(--text-secondary);
  margin: 0;
}
</style>
