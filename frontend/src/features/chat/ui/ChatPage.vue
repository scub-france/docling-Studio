<template>
  <div class="chat" data-e2e="chat-page">
    <header class="ui-page-header">
      <div class="ui-page-header__main">
        <div class="ui-eyebrow">
          <span>{{ t('nav.chat') }}</span>
          <template v-if="store.librarySize !== null">
            <span aria-hidden="true">·</span>
            <span>{{ t('chat.analysed', { documents: count(store.librarySize) }) }}</span>
          </template>
          <template v-if="store.libraryPreparing > 0">
            <span aria-hidden="true">·</span>
            <span role="status" data-e2e="chat-preparing">{{
              t('chat.preparing', { documents: count(store.libraryPreparing) })
            }}</span>
          </template>
        </div>
        <h1 class="ui-title" data-e2e="chat-title">{{ title }}</h1>
      </div>
      <span v-if="model" class="chat-model" :title="t('chat.model')"><i />{{ model }}</span>
    </header>

    <div class="chat-body" :class="{ 'chat-body--page': unfolded }">
      <ChatRail
        :perimeter="perimeter"
        :turn="shownTurn"
        :locked="running"
        :focus="lit && lit.turnId === shownTurn?.id ? lit.n : null"
        :compact="unfolded !== null"
        @choose="choose"
        @cite="(n) => shownTurn && cite(shownTurn.id, n)"
        @point="(n) => (pointed = n === null || !shownTurn ? null : { turnId: shownTurn.id, n })"
      >
        <template #conversations>
          <ChatConversationList
            v-model:open="conversationsOpen"
            :conversations="store.conversations"
            :current-id="store.active?.conversation.id ?? null"
            :has-more="store.nextBefore !== null"
            @rename="store.rename"
            @remove="remove"
            @more="store.loadConversations(true)"
          />
        </template>
      </ChatRail>

      <section class="note" :aria-label="t('chat.note.label')">
        <div ref="scroll" class="note-scroll" @scroll.passive="followIfAtBottom">
          <div class="note-in">
            <p v-if="store.error" class="note-error" role="alert" data-e2e="chat-error">
              {{ store.error }}
            </p>
            <ChatThread
              v-else-if="!store.loading"
              :turns="turns"
              :perimeter="perimeter"
              :shown-id="shownTurn?.id ?? null"
              :focus="lit"
              :busy="running"
              :margin="margin"
              :unfolded="unfolded !== null"
              :rechecking="store.rechecking"
              @cite="cite"
              @point="(at) => (pointed = at)"
              @check="check"
              @margin="(turnId, mode) => (margin = { turnId, mode, opened: [] })"
              @unfold="unfold"
              @retry="retry"
              @show="(turnId) => (shownTurnId = turnId)"
              @recheck="(turnId) => void store.recheck(turnId)"
            />
          </div>
        </div>

        <div class="note-foot">
          <p v-if="store.connectionLost" class="note-notice" role="alert" data-e2e="chat-lost">
            {{ t('chat.lost') }}
            <button
              type="button"
              class="ui-btn ui-btn--sm"
              data-e2e="chat-reconnect"
              @click="store.reload()"
            >
              {{ t('chat.turn.retry') }}
            </button>
          </p>
          <p
            v-if="store.refusal"
            class="note-notice"
            role="alert"
            :data-code="store.refusal.code ?? undefined"
            data-e2e="chat-refusal"
          >
            {{ refusalText }}
          </p>
          <!-- Said before anything is asked: with a model outside the machine,
               what a question reads leaves it. -->
          <p v-if="hosted" class="note-hosted" data-e2e="chat-hosted-notice">
            {{ t('chat.hostedNotice', { company: hosted }) }}
          </p>
          <AskComposer
            :scope="null"
            :running="running"
            :disabled="store.loading || Boolean(store.error)"
            :placeholder="t('chat.placeholder')"
            :hooks="COMPOSER_HOOKS"
            @ask="ask"
            @stop="store.stop()"
          >
            <template #scope>
              <div class="note-scope">
                <ChatPerimeterMenu
                  :current="perimeter"
                  :disabled="running"
                  variant="sentence"
                  @choose="choose"
                />
                <span class="scope-note">
                  {{
                    t(
                      perimeter.perimeter.kind === 'document'
                        ? 'chat.perimeter.noteDocument'
                        : 'chat.perimeter.noteRanked',
                    )
                  }}
                </span>
              </div>
            </template>
          </AskComposer>
        </div>
      </section>

      <!-- The page of a citation, unfolded in the place of the margin: a column of its own. -->
      <ChatPageView
        v-if="unfolded"
        class="chat-unfolded"
        :citations="unfolded.citations"
        :citation="unfolded.citation"
        @go="(n) => page && unfold(page.turnId, n)"
        @close="fold"
      />
    </div>
  </div>
</template>

<script setup lang="ts">
/**
 * The Chat tab: a rail (the conversations, the perimeter, the result of a
 * turn as a score) and the note (the thread, and where a question is
 * written). What belongs to this screen only lives here and is handed down:
 * which turn the rail shows, the citation in focus, the list folded or not,
 * the margin of clippings (closed when a conversation opens), the page
 * unfolded in its place, and the perimeter of a conversation that has no
 * question yet.
 */
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { AskComposer } from '@/features/ask'
import { useFeatureFlagStore } from '@/features/feature-flags'
import { useI18n } from '@/shared/i18n'
import { ROUTES } from '@/shared/routing/names'
import { LIBRARY } from '../perimeter'
import { useChatWords } from '../words'
import { useChatStore } from '../store'
import type { CitationAt, MarginState, PerimeterChoice } from '../types'
import ChatConversationList from './ChatConversationList.vue'
import ChatPageView from './ChatPageView.vue'
import ChatPerimeterMenu from './ChatPerimeterMenu.vue'
import ChatRail from './ChatRail.vue'
import ChatThread from './ChatThread.vue'

const props = defineProps<{
  /** The conversation of the address; none for a new one. */
  conversationId?: string
}>()

const COMPOSER_HOOKS = { input: 'chat-composer-input', run: 'chat-run', stop: 'chat-stop' }

const store = useChatStore()
const flags = useFeatureFlagStore()
const router = useRouter()
const { t } = useI18n()
const { count } = useChatWords()

const conversationsOpen = ref(false)
/** The turn the rail shows; the last one unless another was picked. */
const shownTurnId = ref<string | null>(null)
/** The citation picked by a click, and the one under the pointer or the keyboard focus. */
const focus = ref<CitationAt | null>(null)
const pointed = ref<CitationAt | null>(null)
/** The clippings shown, for the one turn whose margin is open. */
const margin = ref<MarginState | null>(null)
/** The citation whose page is unfolded. */
const page = ref<CitationAt | null>(null)
/** What a conversation not started yet will be asked over. */
const draft = ref<PerimeterChoice>({ perimeter: LIBRARY, label: '', size: null })
const scroll = ref<HTMLElement | null>(null)

const turns = computed(() => store.active?.turns ?? [])
const running = computed(() => store.runningTurn !== null)
const shownTurn = computed(
  () =>
    turns.value.find((turn) => turn.id === shownTurnId.value) ??
    turns.value[turns.value.length - 1] ??
    null,
)
/** What is lit on the staff, in the answer and in the margin: what is pointed at, else what was picked. */
const lit = computed(() => pointed.value ?? focus.value)
/** The page unfolded, with the citations of its turn to step through. */
const unfolded = computed(() => {
  const turn = turns.value.find((candidate) => candidate.id === page.value?.turnId)
  const citation = turn?.citations.find((candidate) => candidate.n === page.value?.n)
  return turn && citation ? { citations: turn.citations, citation } : null
})
const perimeter = computed<PerimeterChoice>(() => {
  if (store.perimeter) return store.perimeter
  const library = draft.value.perimeter.kind === 'library'
  return library ? { ...draft.value, size: store.librarySize } : draft.value
})
const title = computed(() => store.active?.conversation.title || t('chat.conversations.new'))
const model = computed(() => turns.value[turns.value.length - 1]?.modelId ?? null)
/** Who the next answer would be written by, when that is outside this machine. */
const hosted = computed(() => (flags.chatLevel === 'answer' ? flags.askRemote : null))

/** A refusal in the reader's language when it has a code we know, else as the server said it. */
const refusalText = computed(() => {
  const refusal = store.refusal
  if (!refusal?.code) return refusal?.message ?? ''
  const key = `chat.refusal.${refusal.code}${refusal.reason ? `.${refusal.reason}` : ''}`
  const text = t(key)
  return text === key ? refusal.message : text
})

function resetView(): void {
  shownTurnId.value = null
  focus.value = null
  pointed.value = null
  margin.value = null
  page.value = null
}

/** A first question opens the conversation and gives it its address. */
async function ask(question: string): Promise<void> {
  resetView()
  if (!store.active) {
    const id = await store.create(perimeter.value)
    if (!id) return
    await router.replace({ name: ROUTES.CHAT, params: { conversationId: id } })
  }
  await store.ask(question)
}

function retry(turnId: string): void {
  resetView()
  void store.retry(turnId)
}

function choose(choice: PerimeterChoice): void {
  if (store.active) void store.setPerimeter(choice)
  else draft.value = choice
}

/**
 * Pick a citation, from its mark in the answer or on its staff: its turn
 * comes to the rail and its clipping to the margin. Picking it again lets go
 * of both. While a page is unfolded, the page goes to that citation instead.
 */
function cite(turnId: string, n: number): void {
  shownTurnId.value = turnId
  if (page.value) return unfold(turnId, n)
  const same = focus.value?.turnId === turnId && focus.value.n === n
  focus.value = same ? null : { turnId, n }
  const current =
    margin.value?.turnId === turnId ? margin.value : { turnId, mode: 'none' as const, opened: [] }
  const opened = current.opened.filter((item) => item !== n)
  margin.value = { ...current, opened: same ? opened : [...opened, n] }
}

/** "N to check": the margin shows exactly the clippings of the citations to check. */
function check(turnId: string): void {
  margin.value = { turnId, mode: 'uncertain', opened: [] }
  shownTurnId.value = turnId
  const turn = turns.value.find((candidate) => candidate.id === turnId)
  const first = turn?.citations.find((citation) => citation.certainty.level === 'uncertain')
  focus.value = first ? { turnId, n: first.n } : null
}

/** The citation whose clipping unfolded the page: the focus goes back to it when the page folds. */
let opener: CitationAt | null = null

/** Unfold the page of a citation, where the margin was. */
function unfold(turnId: string, n: number): void {
  if (!page.value) opener = { turnId, n }
  page.value = { turnId, n }
  focus.value = { turnId, n }
  shownTurnId.value = turnId
}

/** Fold the page back: the clippings return, and the focus to the one that unfolded it. */
async function fold(): Promise<void> {
  const back = opener
  page.value = null
  opener = null
  if (!back) return
  await nextTick()
  const turn = scroll.value?.querySelector(`[data-e2e="chat-turn"][data-id="${back.turnId}"]`)
  const clip = `[data-e2e="chat-clip"][data-n="${back.n}"] [data-e2e="chat-clip-open"]`
  const mark = `[data-e2e="chat-cite"][data-n="${back.n}"]`
  const target = turn?.querySelector<HTMLElement>(clip) ?? turn?.querySelector<HTMLElement>(mark)
  target?.focus()
}

async function remove(id: string): Promise<void> {
  const current = store.active?.conversation.id === id
  await store.remove(id)
  if (current && !store.active) await router.replace({ name: ROUTES.CHAT })
}

watch(
  () => props.conversationId,
  (id) => {
    resetView()
    if (id) void store.open(id)
    else {
      store.close()
      draft.value = { perimeter: LIBRARY, label: '', size: null }
    }
  },
  { immediate: true },
)

/** How near the bottom, in pixels, the reader still follows a turn as it grows. */
const FOLLOW_SLACK = 48
/** The reader is at the bottom of the thread: the turn that runs is kept in view. */
const following = ref(true)

function followIfAtBottom(): void {
  const el = scroll.value
  if (el) following.value = el.scrollHeight - el.scrollTop - el.clientHeight <= FOLLOW_SLACK
}

function toBottom(): void {
  void nextTick(() => scroll.value?.scrollTo?.({ top: scroll.value.scrollHeight }))
}

// A conversation opens on its last turn, and a question asked brings its turn in view.
watch(
  () => [store.loading, turns.value.length],
  () => {
    following.value = true
    toBottom()
  },
)
// The turn that runs stays in view as it grows, unless the reader scrolled up to read.
watch(
  () => store.runningTurn?.lastEventId,
  () => {
    if (following.value) toBottom()
  },
)

onMounted(() => {
  void store.loadConversations()
  void store.loadLibrary()
})
// Leaving the tab stops listening; the turn goes on, and is found again on return.
onBeforeUnmount(() => {
  store.close()
  store.stopLibrary()
})
</script>

<style scoped>
.chat {
  display: flex;
  min-height: 0;
  flex: 1;
  flex-direction: column;
}
.chat-body {
  display: flex;
  min-height: 0;
  flex: 1;
  overflow: hidden;
  /* The rail and the page are sized against the room there is here, sidebar open or not. */
  container: chat / inline-size;
}
/*
 * A page is unfolded. The three columns share the width so that the answer
 * keeps a measure one reads (about 55 to 75 characters a line) and the page
 * shows whole: the rail narrows to 248px (ChatRail), the note takes up to
 * 580px, the page the rest, 400px at least. Under 1340px the three do not
 * fit: the rail gives way, and comes back when the page is folded.
 */
.chat-body--page .note {
  min-width: 400px;
  flex: 0 1 580px;
}
.chat-body--page .note-in {
  padding-inline: 22px;
}
.chat-unfolded {
  min-width: 400px;
  flex: 1 1 460px;
}
.chat-model {
  display: inline-flex;
  min-width: 0;
  align-items: center;
  gap: 6px;
  color: var(--text-muted);
  font:
    500 11px/1 var(--font-mono),
    monospace;
  white-space: nowrap;
}
.chat-model i {
  width: 6px;
  height: 6px;
  flex: none;
  border-radius: 50%;
  background: var(--success);
  box-shadow: 0 0 0 3px var(--success-muted);
}
/* The note: the thread at the centre, under a wash of the highlighters. */
.note {
  display: flex;
  min-width: 0;
  flex: 1;
  flex-direction: column;
  background:
    radial-gradient(
      90% 240px at 70% -80px,
      color-mix(in srgb, var(--highlighter) 24%, transparent),
      transparent 75%
    ),
    var(--bg-surface);
}
.note-scroll {
  min-height: 0;
  flex: 1;
  overflow-x: hidden;
  overflow-y: auto;
  /* A turn puts its clippings beside its answer, or under it, by the room there is here. */
  container: note / inline-size;
}
.note-in {
  display: flex;
  min-height: 100%;
  max-width: 900px;
  box-sizing: border-box;
  flex-direction: column;
  margin: 0 auto;
  padding: 24px 28px 20px;
}
.note-foot {
  width: 100%;
  max-width: 900px;
  flex: none;
  box-sizing: border-box;
  margin: 0 auto;
  padding: 0 14px;
}
.note-error,
.note-notice {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin: 0;
  padding: 0 16px 8px;
  color: var(--error);
  font-size: 13px;
}
.note-error {
  padding: 0;
}
.note-hosted {
  margin: 0;
  padding: 0 16px 8px;
  color: var(--text-muted);
  font-size: 12px;
  line-height: 1.45;
}
.note-scope {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 8px;
}
.scope-note {
  min-width: 0;
  overflow: hidden;
  color: var(--text-muted);
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>
