<template>
  <div class="share-link-page" data-e2e="share-link-page">
    <div class="share-link-page__card">
      <div
        v-if="!errorMessage"
        class="share-link-page__status"
        role="status"
        aria-live="polite"
        data-e2e="share-link-redeeming"
      >
        <span class="share-link-page__spinner" aria-hidden="true" />
        <h1 class="share-link-page__title">{{ t('shareLink.redeeming') }}</h1>
      </div>

      <div v-else role="alert" data-e2e="share-link-redeem-error">
        <h1 class="share-link-page__title share-link-page__title--error">
          {{ t('shareLink.redeemErrorTitle') }}
        </h1>
        <p class="share-link-page__subtitle">{{ errorMessage }}</p>
        <RouterLink
          :to="{ name: ROUTES.DOCS_LIBRARY }"
          class="share-link-page__back"
          data-e2e="share-link-library"
        >
          {{ t('shareLink.backToLibrary') }}
        </RouterLink>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
/**
 * Redeems a share link (`/share-link#<token>`) for the signed-in user, then
 * opens the document. The app shell shows the sign-in gate first, and the
 * login flow returns here with the fragment intact. The token lives in the
 * fragment so it is never sent to a server or written to an access log.
 */
import { onMounted, ref } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { redeemShareLink } from '@/features/collaboration'
import { ApiError } from '@/shared/api/http'
import { useI18n } from '@/shared/i18n'
import { ROUTES } from '@/shared/routing/names'

const route = useRoute()
const router = useRouter()
const { t } = useI18n()

const errorMessage = ref<string | null>(null)

function readToken(hash: string): string {
  const raw = hash.startsWith('#') ? hash.slice(1) : hash
  try {
    return decodeURIComponent(raw).trim()
  } catch {
    return ''
  }
}

onMounted(async () => {
  const token = readToken(route.hash)
  if (!token) {
    errorMessage.value = t('shareLink.invalid')
    return
  }
  try {
    const { documentId } = await redeemShareLink(token)
    await router.replace({ name: ROUTES.DOC_WORKSPACE, params: { id: documentId } })
  } catch (err) {
    if (err instanceof ApiError && err.status === 404) {
      errorMessage.value = t('shareLink.invalid')
    } else if (err instanceof ApiError && err.status === 429) {
      errorMessage.value = t('shareLink.tooManyAttempts')
    } else {
      errorMessage.value = err instanceof Error && err.message ? err.message : t('shareLink.error')
    }
    // Drop the dead token from the address bar.
    await router.replace({ name: ROUTES.SHARE_LINK })
  }
})
</script>

<style scoped>
.share-link-page {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: calc(100vh - var(--topbar-height, 48px));
  padding: 2rem;
}

.share-link-page__card {
  width: 100%;
  max-width: 28rem;
  padding: 2.5rem 2rem;
  border: 1px solid var(--border);
  border-radius: var(--radius-lg, 12px);
  background: var(--bg-surface);
  text-align: center;
}

.share-link-page__spinner {
  display: inline-block;
  width: 1.75rem;
  height: 1.75rem;
  margin-bottom: 1rem;
  border: 2px solid var(--border-light);
  border-top-color: var(--accent);
  border-radius: 50%;
  animation: share-link-spin 0.8s linear infinite;
}

@keyframes share-link-spin {
  to {
    transform: rotate(360deg);
  }
}

.share-link-page__title {
  margin: 0 0 0.5rem;
  color: var(--text);
  font-size: 1.25rem;
  font-weight: 600;
}

.share-link-page__title--error {
  color: var(--error);
}

.share-link-page__subtitle {
  margin: 0;
  color: var(--text-secondary);
  font-size: 0.9375rem;
  line-height: 1.5;
}

.share-link-page__back {
  display: inline-block;
  margin-top: 1.5rem;
  padding: 0.5rem 1rem;
  border: 1px solid var(--accent);
  border-radius: var(--radius-sm, 6px);
  color: var(--accent);
  font-size: 0.875rem;
  text-decoration: none;
}

.share-link-page__back:hover {
  background: var(--accent);
  color: var(--on-accent);
}

@media (prefers-reduced-motion: reduce) {
  .share-link-page__spinner {
    animation: none;
  }
}
</style>
