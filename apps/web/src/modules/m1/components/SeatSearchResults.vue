<script setup lang="ts">
import { computed } from 'vue';
import AppIcon from '../../../shared/components/AppIcon.vue';
import { hourLabel } from '../search';
import type { Seat } from '../api';

const props = defineProps<{ seats: Seat[]; selectedId?: string; busy: boolean }>();
defineEmits<{ select: [seat: Seat] }>();
const socketLabels = { FIXED: '固定插座', RAIL: '导轨插座', NONE: '无插座' };

// The API sorts by building, room code and natural seat number. Keep that order.
const rooms = computed(() => {
  const groups = new Map<string, { room: Seat; seats: Seat[] }>();
  for (const seat of props.seats) {
    const group = groups.get(seat.roomId);
    if (group) group.seats.push(seat);
    else groups.set(seat.roomId, { room: seat, seats: [seat] });
  }
  return [...groups.values()];
});
</script>

<template>
  <div class="feature-list">
    <details v-for="{ room, seats: available } in rooms" :key="room.roomId" class="feature-panel ui-panel" open>
      <summary>
        <span class="room-info">
          <strong>{{ room.roomName }}</strong>
          <span class="feature-note">
            <span v-if="room.building">{{ room.building }} · </span>
            <span v-if="room.roomCode">{{ room.roomCode }} · </span>
            <span v-if="room.openHour != null && room.closeHour != null">
              {{ hourLabel(room.openHour) }}–{{ hourLabel(room.closeHour) }} 开放
            </span>
          </span>
        </span>
        <span class="count">{{ available.length }} 个可预约座位</span>
        <AppIcon name="chevron-down" :size="18" />
      </summary>
      <div class="seat-grid">
        <button v-for="seat in available" :key="seat.id" type="button" :disabled="busy"
          class="seat" :aria-pressed="selectedId === seat.id"
          :aria-label="`${room.roomName} ${seat.number}号座位，${socketLabels[seat.socketType]}`"
          @click="$emit('select', seat)">
          <AppIcon name="seat" :size="21" />
          <strong>{{ seat.number }}</strong>
          <span class="power"><AppIcon v-if="seat.hasSocket" name="plug" :size="13" />{{ socketLabels[seat.socketType] }}</span>
          <span>{{ selectedId === seat.id ? '已选择' : '预约' }}</span>
        </button>
      </div>
    </details>
  </div>
</template>

<style scoped src="../../../shared/styles/feature.css"></style>
<style scoped>
details { min-width: 0; margin: 0; }
summary { display: flex; align-items: center; gap: 10px; cursor: pointer; flex-wrap: wrap; list-style: none; }
summary::-webkit-details-marker { display: none; }
details:not([open]) summary > svg { transform: rotate(-90deg); }
.room-info { display: grid; gap: 4px; flex: 1 1 170px; overflow-wrap: anywhere; }
.room-info strong { font-size: 18px; }
.count { color: var(--color-brand); font-size: 13px; }
.seat-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 96px), 1fr)); gap: 12px; margin-top: 18px; }
.seat { display: flex; flex-direction: column; align-items: center; gap: 6px; min-width: 0; border: 1px solid #c4dadd;
  border-radius: 9px; background: #f5faf9; color: var(--color-brand); padding: 12px 6px; font-size: 13px; }
.seat strong { overflow-wrap: anywhere; max-width: 100%; font-size: 15px; }
.power { display: inline-flex; align-items: center; gap: 4px; font-size: 12px; color: var(--color-muted); }
.seat[aria-pressed=true] { border-color: var(--color-brand); box-shadow: inset 0 0 0 1px var(--color-brand); background: var(--color-brand-soft); }
</style>
