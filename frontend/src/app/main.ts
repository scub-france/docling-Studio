import { createApp } from 'vue'
import { createPinia } from 'pinia'
import { bootstrapAuthAndFlags, router } from './router'
import App from './App.vue'

const app = createApp(App)
app.use(createPinia())
app.use(router)

// Kick off coordinated auth + feature-flag bootstrap eagerly on non-callback
// routes so initial navigation shares the same idempotent in-flight promise
// without racing OIDC PKCE code exchange on `/auth/callback`.
if (typeof window === 'undefined' || window.location.pathname !== '/auth/callback') {
  void bootstrapAuthAndFlags()
}

app.mount('#app')
