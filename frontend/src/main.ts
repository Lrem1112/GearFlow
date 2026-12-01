import { createApp } from 'vue'

import App from './App.vue'
import router from './router'
import { pinia } from './stores'
import { useAuthStore } from './stores/auth'
import './styles/main.css'

const app = createApp(App)

app.use(pinia)
useAuthStore(pinia).ensureValidSession()
app.use(router)
app.mount('#app')
