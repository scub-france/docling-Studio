// @vitest-environment jsdom
import { mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h, nextTick, ref } from 'vue'

import type { Document } from '../shared/types'
import { layoutTable, type ZoomLevel } from './HomeStacks.logic'
import { useTableCamera } from './useTableCamera'

const doc = (id: string) =>
  ({ id, filename: `${id}.pdf`, pageCount: 10, createdAt: '2026-12-05T10:00:00' }) as Document

function mountCamera() {
  const zoom = ref<ZoomLevel>('library')
  const selectedId = ref<string | null>('d1')
  const table = ref(layoutTable([doc('d1'), doc('d2')], new Map()))
  let camera!: ReturnType<typeof useTableCamera>
  const wrapper = mount(
    defineComponent({
      setup() {
        camera = useTableCamera(table, zoom, selectedId)
        return () => h('div', { ref: camera.stageRef })
      },
    }),
  )
  return { wrapper, camera, zoom, selectedId }
}

const pointer = (type: string, x: number, y = 0) =>
  ({ type, button: 0, pointerId: 1, clientX: x, clientY: y, target: document.body }) as never

describe('useTableCamera', () => {
  beforeEach(() => vi.useFakeTimers())
  afterEach(() => vi.useRealTimers())

  it('zooms by hand, and starts again from the camera when a zoom level is chosen', async () => {
    const { camera, zoom } = mountCamera()
    const start = camera.scale.value

    camera.zoomBy(2)
    expect(camera.scale.value).toBeCloseTo(start * 2)

    zoom.value = 'month'
    await nextTick()
    zoom.value = 'library'
    await nextTick()
    expect(camera.scale.value).toBeCloseTo(start)
  })

  it('moves the table under a drag, and swallows the click that ends it', () => {
    const { camera } = mountCamera()
    const before = camera.planeTransform.value

    camera.onPointerDown(pointer('pointerdown', 0))
    camera.onPointerMove(pointer('pointermove', 30))
    expect(camera.moving.value).toBe(true)
    expect(camera.planeTransform.value).not.toBe(before)

    camera.onPointerUp(pointer('pointerup', 30))
    expect(camera.moving.value).toBe(false)
    const click = { stopPropagation: vi.fn(), preventDefault: vi.fn() }
    camera.onClickCapture(click as never)
    expect(click.stopPropagation).toHaveBeenCalled()
  })

  it('stops the table at a hard cap, however far it is dragged', () => {
    const { camera } = mountCamera()
    const dragTo = (x: number, y: number) => {
      camera.onPointerDown(pointer('pointerdown', 0, 0))
      camera.onPointerMove(pointer('pointermove', x, y))
      camera.onPointerUp(pointer('pointerup', x, y))
      return camera.planeTransform.value
    }

    const far = dragTo(5000, 5000)
    expect(dragTo(50000, 50000)).toBe(far)
    const pan = /translate\(([-\d.]+)px, ([-\d.]+)px\)/.exec(far)!
    expect(Math.abs(Number(pan[1]))).toBeLessThan(1100)
    expect(Math.abs(Number(pan[2]))).toBeLessThan(640)
  })

  it('lets a click through when the press hardly moved', () => {
    const { camera } = mountCamera()

    camera.onPointerDown(pointer('pointerdown', 0))
    camera.onPointerMove(pointer('pointermove', 2))
    camera.onPointerUp(pointer('pointerup', 2))

    expect(camera.moving.value).toBe(false)
    const click = { stopPropagation: vi.fn(), preventDefault: vi.fn() }
    camera.onClickCapture(click as never)
    expect(click.stopPropagation).not.toHaveBeenCalled()
  })

  it('zooms with the wheel, and settles once the wheel stops', () => {
    const { camera, wrapper } = mountCamera()
    const start = camera.scale.value
    vi.spyOn(wrapper.element, 'getBoundingClientRect').mockReturnValue({
      left: 0,
      top: 0,
      width: 1000,
      height: 600,
    } as DOMRect)

    camera.onWheel({
      deltaY: -100,
      deltaMode: 0,
      ctrlKey: false,
      clientX: 500,
      clientY: 300,
    } as never)
    expect(camera.scale.value).toBeGreaterThan(start)
    expect(camera.moving.value).toBe(true)

    vi.advanceTimersByTime(200)
    expect(camera.moving.value).toBe(false)
  })
})
