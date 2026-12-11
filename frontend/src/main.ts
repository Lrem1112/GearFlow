import { createApp } from 'vue'

import { registerUnauthorizedHandler } from './api'
import App from './App.vue'
import router from './router'
import { pinia } from './stores'
import { useAuthStore } from './stores/auth'
import './styles/main.css'

const app = createApp(App)

app.use(pinia)
const auth = useAuthStore(pinia)
auth.ensureValidSession()

registerUnauthorizedHandler(() => {
  auth.clearSession()
  const current = router.currentRoute.value
  if (current.name !== 'login') {
    const redirect = current.fullPath && current.fullPath !== '/' ? current.fullPath : undefined
    void router.replace(redirect ? { name: 'login', query: { redirect } } : { name: 'login' })
  }
})

app.use(router)
app.mount('#app')
