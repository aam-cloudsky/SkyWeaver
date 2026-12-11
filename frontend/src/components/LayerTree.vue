<template>

  <div class="layer-tree">

    <h2>Layers</h2>

    <label v-for="layer in LAYERS" :key="layer.id">
      <input
        type="checkbox"
        :checked="visible[layer.id]"
        @change="toggle(layer.id, ($event.target as HTMLInputElement).checked)"
      />
      {{ layer.label }}
    </label>

  </div>

</template>

<script setup lang="ts">
import { reactive } from 'vue'

// The layers of the map. Routes over the hexagons stay available; the
// straight corridors, which Loom flies, are the ones shown at first.
const LAYERS = [
  { id: 'droneports', label: 'Droneports' },
  { id: 'heliports', label: 'Heliports' },
  { id: 'routes', label: 'Routes (hexagons)' },
  { id: 'corridors', label: 'Air Corridors (straight)' },
  { id: 'aircraft', label: 'Aircraft' },
] as const

type LayerId = (typeof LAYERS)[number]['id']

const visible = reactive<Record<LayerId, boolean>>({
  droneports: true,
  heliports: true,
  routes: false,
  corridors: true,
  aircraft: true,
})

function toggle(id: LayerId, value: boolean) {
  visible[id] = value
  window.dispatchEvent(
    new CustomEvent('skyweaver-layer-visibility-change', {
      detail: { [id]: value },
    }),
  )
}
</script>

<style scoped>

.layer-tree {
  display: flex;
  flex-direction: column;

  gap: 10px;
}

label {
  display: flex;
  align-items: center;

  gap: 8px;

  cursor: pointer;
}
</style>
