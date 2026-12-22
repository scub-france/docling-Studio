/**
 * The camera of the home page's table (#472): the stage is measured, the
 * table fitted into it at the zoom level chosen, and the reader can zoom and
 * move freely on top of that. The wheel (or a pinch on a trackpad) zooms
 * where the pointer is, a drag moves the table, + and − zoom on the centre.
 * The table cannot be dragged out of sight.
 * Choosing a zoom level, or another document close in, starts again from
 * the camera.
 */
import { computed, onBeforeUnmount, onMounted, ref, watch, type Ref } from 'vue'

import {
  clampPan,
  placeCamera,
  TILT_X,
  TURN_Z,
  zoomAround,
  type Table,
  type ZoomLevel,
} from './HomeStacks.logic'

/** The stage before it is measured (and in tests, where nothing is). */
const DEFAULT_STAGE = { width: 1100, height: 640 }
/** A press that moves less than this, in px, is a click, not a drag. */
const DRAG_THRESHOLD = 4
/** A wheel that counts in lines: one line, in px. */
const WHEEL_LINE_PX = 16
/** Zoom speed per px of wheel: a pinch comes in small steps, a wheel in large ones. */
const PINCH_SPEED = 0.01
const WHEEL_SPEED = 0.0015
/** A wheel has no end event: the table settles this long after the last one. */
const WHEEL_SETTLE_MS = 160

interface Drag {
  pointerId: number
  x: number
  y: number
  from: { x: number; y: number }
}

export function useTableCamera(
  table: Ref<Table>,
  zoom: Ref<ZoomLevel>,
  selectedId: Ref<string | null>,
) {
  const { stageRef, stage } = measureStage()
  const camera = computed(() => placeCamera(table.value, zoom.value, selectedId.value, stage.value))

  const freeZoom = ref(1)
  const pan = ref({ x: 0, y: 0 })
  const scale = computed(() => camera.value.scale * freeZoom.value)
  /** The table is never dragged, nor zoomed, out of sight. */
  const hold = (next: { x: number; y: number }) =>
    clampPan(next, table.value, { ...camera.value, scale: scale.value }, stage.value)

  function resetFreeView(): void {
    freeZoom.value = 1
    pan.value = { x: 0, y: 0 }
  }
  watch(zoom, resetFreeView)
  watch(selectedId, () => {
    if (zoom.value !== 'library') resetFreeView()
  })

  /** Zoom by `factor` keeping the point `at` (from the centre of the stage) where it is. */
  function zoomBy(factor: number, at = { x: 0, y: 0 }): void {
    const next = zoomAround({ scale: scale.value, pan: pan.value }, factor, at, camera.value.lift)
    freeZoom.value = next.scale / camera.value.scale
    pan.value = hold(next.pan)
  }

  const wheel = useWheelZoom(stageRef, zoomBy)
  const drag = useDragPan(stageRef, pan, hold)
  /** The table follows the hand at once, without its transition. */
  const moving = computed(() => wheel.wheeling.value || drag.dragging.value)

  const planeTransform = computed(() => {
    const { cx, cy, lift } = camera.value
    const dx = table.value.width / 2 - cx
    const dy = table.value.height / 2 - cy
    return `translate(${pan.value.x}px, ${lift + pan.value.y}px) scale(${scale.value}) rotateX(${TILT_X}deg) rotateZ(${TURN_Z}deg) translate(${dx}px, ${dy}px)`
  })

  return {
    stageRef,
    scale,
    moving,
    planeTransform,
    zoomBy,
    onWheel: wheel.onWheel,
    onPointerDown: drag.onPointerDown,
    onPointerMove: drag.onPointerMove,
    onPointerUp: drag.onPointerUp,
    onClickCapture: drag.onClickCapture,
  }
}

/** The size of the stage, followed as it changes. */
function measureStage() {
  const stageRef = ref<HTMLElement | null>(null)
  const stage = ref(DEFAULT_STAGE)
  let observer: ResizeObserver | null = null

  onMounted(() => {
    if (!stageRef.value || typeof ResizeObserver === 'undefined') return
    observer = new ResizeObserver(([entry]) => {
      const { width, height } = entry.contentRect
      if (width > 0 && height > 0) stage.value = { width, height }
    })
    observer.observe(stageRef.value)
  })
  onBeforeUnmount(() => observer?.disconnect())

  return { stageRef, stage }
}

/** The wheel zooms where the pointer is. */
function useWheelZoom(
  stageRef: Ref<HTMLElement | null>,
  zoomBy: (factor: number, at: { x: number; y: number }) => void,
) {
  const wheeling = ref(false)
  let settle: ReturnType<typeof setTimeout> | null = null

  function onWheel(event: WheelEvent): void {
    const rect = stageRef.value?.getBoundingClientRect()
    if (!rect) return
    const delta = event.deltaY * (event.deltaMode === 1 ? WHEEL_LINE_PX : 1)
    // A pinch on a trackpad comes as a wheel with ctrlKey, in small steps.
    const factor = Math.exp(-delta * (event.ctrlKey ? PINCH_SPEED : WHEEL_SPEED))
    wheeling.value = true
    zoomBy(factor, {
      x: event.clientX - rect.left - rect.width / 2,
      y: event.clientY - rect.top - rect.height / 2,
    })
    if (settle) clearTimeout(settle)
    settle = setTimeout(() => (wheeling.value = false), WHEEL_SETTLE_MS)
  }
  onBeforeUnmount(() => {
    if (settle) clearTimeout(settle)
  })

  return { wheeling, onWheel }
}

/** A drag moves the table; the click that ends it must not select a stack. */
function useDragPan(
  stageRef: Ref<HTMLElement | null>,
  pan: Ref<{ x: number; y: number }>,
  hold: (next: { x: number; y: number }) => { x: number; y: number },
) {
  /** The table is under the hand right now. */
  const dragging = ref(false)
  let drag: Drag | null = null
  /** The last press was a drag: the click it ends with is swallowed. */
  let dragged = false

  function onPointerDown(event: PointerEvent): void {
    if (event.button !== 0 || (event.target as Element).closest('.overlay')) return
    drag = {
      pointerId: event.pointerId,
      x: event.clientX,
      y: event.clientY,
      from: { ...pan.value },
    }
    dragged = false
  }
  function onPointerMove(event: PointerEvent): void {
    if (!drag || event.pointerId !== drag.pointerId) return
    const dx = event.clientX - drag.x
    const dy = event.clientY - drag.y
    if (!dragged && Math.hypot(dx, dy) < DRAG_THRESHOLD) return
    if (!dragged) {
      dragged = true
      dragging.value = true
      stageRef.value?.setPointerCapture?.(event.pointerId)
    }
    pan.value = hold({ x: drag.from.x + dx, y: drag.from.y + dy })
  }
  function onPointerUp(event: PointerEvent): void {
    if (!drag || event.pointerId !== drag.pointerId) return
    drag = null
    dragging.value = false
  }
  /** A drag ends with a click: it must not select the stack it ended on. */
  function onClickCapture(event: MouseEvent): void {
    if (!dragged) return
    dragged = false
    event.stopPropagation()
    event.preventDefault()
  }

  return { dragging, onPointerDown, onPointerMove, onPointerUp, onClickCapture }
}
